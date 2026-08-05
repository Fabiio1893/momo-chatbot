import json
import os
import re
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

from neo4j import GraphDatabase
from openai import OpenAI

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass


GRAPH_LABELS = [
    "Module",
    "Class",
    "Relation",
    "CompetencyQuestion",
    "Instance",
    "InstanceProperty",
    "SourceRef",
]

SOURCE_SECTION_CLASS_ID = "CLS-SourceTraceability-002"
CONFIG_FILE = Path(__file__).with_name("neo4j_instnace.txt")
LOCAL_SECRETS_FILE = Path(__file__).parent / ".streamlit" / "secrets.toml"

GRAPH_EXPANSION_HOPS = 2
SEED_NODE_LIMIT = 12
GRAPH_TRIPLE_LIMIT = 120
SOURCE_SECTION_LIMIT = 8


def load_local_config() -> dict[str, str]:
    if not CONFIG_FILE.exists():
        return {}

    aliases = {
        "username": "NEO4J_USER",
        "user": "NEO4J_USER",
        "neo4j_user": "NEO4J_USER",
        "neo4j_username": "NEO4J_USER",
        "password": "NEO4J_PASSWORD",
        "neo4j_password": "NEO4J_PASSWORD",
        "uri": "NEO4J_URI",
        "url": "NEO4J_URI",
        "connection_uri": "NEO4J_URI",
        "neo4j_uri": "NEO4J_URI",
        "database": "NEO4J_DATABASE",
        "neo4j_database": "NEO4J_DATABASE",
        "openai_api_key": "OPENAI_API_KEY",
        "openai_model": "OPENAI_MODEL",
    }
    values: dict[str, str] = {}

    for raw_line in CONFIG_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "=" in line:
            key, value = line.split("=", 1)
        elif ":" in line and not line.lower().startswith(("neo4j://", "neo4j+s://", "bolt://", "bolt+s://")):
            key, value = line.split(":", 1)
        else:
            if line.lower().startswith(("neo4j://", "neo4j+s://", "bolt://", "bolt+s://")):
                values.setdefault("NEO4J_URI", line)
            elif "databases.neo4j.io" in line:
                values.setdefault("NEO4J_URI", f"neo4j+s://{line}")
            continue

        normalized_key = re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")
        target_key = aliases.get(normalized_key, key.strip())
        clean_value = value.strip().strip('"').strip("'")
        if clean_value:
            values[target_key] = clean_value

    return values


def load_local_secrets_config() -> dict[str, str]:
    if not LOCAL_SECRETS_FILE.exists():
        return {}

    try:
        values = tomllib.loads(LOCAL_SECRETS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}

    supported_keys = {
        "NEO4J_URI",
        "NEO4J_USER",
        "NEO4J_USERNAME",
        "NEO4J_PASSWORD",
        "NEO4J_DATABASE",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
    }
    return {
        ("NEO4J_USER" if key == "NEO4J_USERNAME" else key): str(value)
        for key, value in values.items()
        if key in supported_keys and value is not None
    }


LOCAL_CONFIG = load_local_config()
LOCAL_SECRETS_CONFIG = load_local_secrets_config()


def get_cfg(key: str, default: str | None = None) -> str | None:
    return os.getenv(key) or LOCAL_SECRETS_CONFIG.get(key) or LOCAL_CONFIG.get(key) or default


NEO4J_URI = get_cfg("NEO4J_URI")
NEO4J_USER = get_cfg("NEO4J_USER") or get_cfg("NEO4J_USERNAME")
NEO4J_PASSWORD = get_cfg("NEO4J_PASSWORD")
NEO4J_DATABASE = get_cfg("NEO4J_DATABASE", "neo4j")
OPENAI_MODEL = get_cfg("OPENAI_MODEL", "gpt-4.1-mini")


@lru_cache(maxsize=4)
def get_driver(uri: str, user: str, password: str):
    return GraphDatabase.driver(uri, auth=(user, password))


@lru_cache(maxsize=4)
def get_openai_client(api_key: str):
    return OpenAI(api_key=api_key)


def cypher_query(driver, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with driver.session(database=NEO4J_DATABASE) as session:
        return [row.data() for row in session.run(query, params or {})]


def llm_json(api_key: str, prompt: str) -> Any:
    client = get_openai_client(api_key)
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "Return only valid JSON. No prose."},
            {"role": "user", "content": prompt},
        ],
    )
    text = response.choices[0].message.content.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}|\[.*\]", text, re.S)
        if not match:
            return None
        return json.loads(match.group(0))


def fallback_terms(question: str) -> list[str]:
    stopwords = {
        "the",
        "and",
        "oder",
        "und",
        "was",
        "wie",
        "why",
        "what",
        "which",
        "with",
        "about",
        "from",
        "eine",
        "einer",
        "der",
        "die",
        "das",
        "zur",
        "zum",
        "ist",
        "sind",
    }
    words = re.findall(r"[A-Za-zÄÖÜäöüß0-9_-]+", question)
    terms = [word for word in words if len(word) > 3 and word.lower() not in stopwords]
    cq_ids = re.findall(r"CQ-\d{3}", question.upper())
    return list(dict.fromkeys(cq_ids + terms))[:10]


def plan_query(api_key: str, question: str, conversation_context: str = "") -> dict[str, Any]:
    prompt = f"""
Classify the user's message and, when useful, translate it into retrieval hints for a MOMo nuclear-engineering knowledge graph.

The assistant should support natural conversation, not only direct question answering.
Treat greetings, thanks, acknowledgements, social remarks, and vague continuations as conversational unless they need graph evidence.
For factual MOMo or nuclear-engineering claims, retrieval is required.
The user may not know internal identifiers or modeling vocabulary. Do not assume they intended internal concepts unless they explicitly named them.

Extract:
- responseMode:
  - "conversational" for greetings, thanks, short acknowledgements, or non-factual chat.
  - "retrieve" for factual questions or requests that need MOMo evidence.
  - "clarify" when the user likely wants help but the request is too ambiguous to retrieve useful evidence.
- searchTerms: concise domain terms, synonyms, acronyms, named concepts, and likely labels from the user's question.
- competencyQuestionIds: exact CQ ids only when the user explicitly wrote an id like CQ-001.
- moduleIds: exact module ids only when the user explicitly wrote an id like MOD-SafetyRisk.

Return JSON with exactly these keys:
{{"responseMode": "conversational", "searchTerms": [], "competencyQuestionIds": [], "moduleIds": []}}

Recent conversation:
{conversation_context or "No prior conversation."}

User message:
{question}
"""
    data = llm_json(api_key, prompt)
    if not isinstance(data, dict):
        return {
            "responseMode": "retrieve",
            "searchTerms": fallback_terms(question),
            "competencyQuestionIds": [],
            "moduleIds": [],
        }

    response_mode = str(data.get("responseMode", "retrieve")).strip().lower()
    if response_mode not in {"conversational", "retrieve", "clarify"}:
        response_mode = "retrieve"

    search_terms = [str(x).strip() for x in data.get("searchTerms", []) if str(x).strip()]
    cq_ids = [str(x).strip().upper() for x in data.get("competencyQuestionIds", []) if str(x).strip()]
    module_ids = [str(x).strip() for x in data.get("moduleIds", []) if str(x).strip()]

    explicit_cq_ids = re.findall(r"CQ-\d{3}", question.upper())
    for cq_id in explicit_cq_ids:
        if cq_id not in cq_ids:
            cq_ids.append(cq_id)

    if not search_terms:
        search_terms = fallback_terms(question)

    return {
        "responseMode": response_mode,
        "searchTerms": list(dict.fromkeys(search_terms))[:12],
        "competencyQuestionIds": list(dict.fromkeys(cq_ids))[:8],
        "moduleIds": list(dict.fromkeys(module_ids))[:8],
    }


def find_seed_nodes(
    driver,
    search_terms: list[str],
    cq_ids: list[str],
    module_ids: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    query = """
    MATCH (n)
    WHERE any(label IN labels(n) WHERE label IN $labels)
    WITH n,
         coalesce(n.id, "") + " " +
         coalesce(n.name, "") + " " +
         coalesce(n.description, "") + " " +
         coalesce(n.question, "") + " " +
         coalesce(toString(n.value), "") AS haystack
    WITH n, haystack,
         size([term IN $terms WHERE toLower(haystack) CONTAINS toLower(term)]) AS termScore,
         CASE WHEN n.id IN $cqIds THEN 5 ELSE 0 END AS cqScore,
         CASE WHEN n.id IN $moduleIds THEN 5 ELSE 0 END AS moduleScore
    WITH n, termScore + cqScore + moduleScore AS score
    WHERE score > 0
    RETURN labels(n) AS labels,
           n.id AS id,
           coalesce(n.name, n.question, n.value, n.id) AS name,
           coalesce(n.description, "") AS description,
           score
    ORDER BY score DESC, id
    LIMIT $limit
    """
    return cypher_query(
        driver,
        query,
        {
            "labels": GRAPH_LABELS,
            "terms": search_terms,
            "cqIds": cq_ids,
            "moduleIds": module_ids,
            "limit": limit,
        },
    )


def expand_graph_context(driver, seed_ids: list[str], hops: int, max_triples: int) -> list[dict[str, Any]]:
    if not seed_ids:
        return []

    safe_hops = max(1, min(int(hops), 3))
    query = f"""
    MATCH (seed)
    WHERE seed.id IN $seedIds
    MATCH p=(seed)-[*1..{safe_hops}]-(neighbor)
    UNWIND relationships(p) AS rel
    WITH DISTINCT rel
    WITH startNode(rel) AS a, type(rel) AS predicate, endNode(rel) AS b
    WHERE any(label IN labels(a) WHERE label IN $labels)
      AND any(label IN labels(b) WHERE label IN $labels)
    RETURN labels(a) AS subjectLabels,
           properties(a) AS subject,
           predicate,
           labels(b) AS objectLabels,
           properties(b) AS object
    LIMIT $maxTriples
    """
    return cypher_query(
        driver,
        query,
        {"seedIds": seed_ids, "labels": GRAPH_LABELS, "maxTriples": max_triples},
    )


def collect_scope_from_triples(triples: list[dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    cq_ids: set[str] = set()
    module_ids: set[str] = set()
    source_ids: set[str] = set()

    for triple in triples:
        for side in ("subject", "object"):
            node = triple.get(side) or {}
            node_id = node.get("id")
            if isinstance(node_id, str):
                if node_id.startswith("CQ-"):
                    cq_ids.add(node_id)
                elif node_id.startswith("MOD-"):
                    module_ids.add(node_id)
                elif node_id.startswith("SRC-") and "-SEC-" not in node_id and "-WD-" not in node_id and "-SR-" not in node_id:
                    source_ids.add(node_id)

    return sorted(cq_ids), sorted(module_ids), sorted(source_ids)


def retrieve_source_sections(
    driver,
    search_terms: list[str],
    cq_ids: list[str],
    module_ids: list[str],
    source_ids: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    query = """
    MATCH (section:Instance)-[:INSTANCE_OF]->(:Class {id: $sourceSectionClassId})
    OPTIONAL MATCH (section)-[:SUPPORTS_CQ]->(cq:CompetencyQuestion)
    OPTIONAL MATCH (section)-[:IN_MODULE]->(module:Module)
    OPTIONAL MATCH (section)-[:CITES_SOURCE]->(source:SourceRef)
    OPTIONAL MATCH (section)-[:HAS_PROPERTY]->(property:InstanceProperty)
    WITH section,
         collect(DISTINCT cq.id) AS cqIds,
         collect(DISTINCT module.id) AS moduleIds,
         collect(DISTINCT source.id) AS sourceIds,
         collect(DISTINCT {name: property.name, value: property.value}) AS properties
    WITH section, cqIds, moduleIds, sourceIds, properties,
         coalesce(section.name, "") + " " +
         coalesce(section.description, "") + " " +
         reduce(text = "", property IN properties | text + " " + coalesce(toString(property.value), "")) AS haystack
    WITH section, cqIds, moduleIds, sourceIds, properties, haystack,
         size([term IN $terms WHERE toLower(haystack) CONTAINS toLower(term)]) AS termScore,
         size([cqId IN cqIds WHERE cqId IN $cqIds]) AS cqScore,
         size([moduleId IN moduleIds WHERE moduleId IN $moduleIds]) AS moduleScore,
         size([sourceId IN sourceIds WHERE sourceId IN $sourceIds]) AS sourceScore
    WITH section, cqIds, moduleIds, sourceIds, properties,
         termScore + cqScore + moduleScore + sourceScore AS score
    WHERE score > 0
    RETURN section.id AS id,
           section.name AS name,
           section.description AS description,
           cqIds,
           moduleIds,
           sourceIds,
           properties,
           score
    ORDER BY score DESC, id
    LIMIT $limit
    """
    return cypher_query(
        driver,
        query,
        {
            "sourceSectionClassId": SOURCE_SECTION_CLASS_ID,
            "terms": search_terms,
            "cqIds": cq_ids,
            "moduleIds": module_ids,
            "sourceIds": source_ids,
            "limit": limit,
        },
    )


def node_title(labels: list[str], props: dict[str, Any]) -> str:
    label = next((label for label in labels if label in GRAPH_LABELS), labels[0] if labels else "Node")
    value = props.get("name") or props.get("question") or props.get("value") or props.get("id")
    return f"{label}:{value}"


def format_triples(triples: list[dict[str, Any]]) -> str:
    lines = []
    for triple in triples:
        subject = node_title(triple.get("subjectLabels", []), triple.get("subject", {}))
        obj = node_title(triple.get("objectLabels", []), triple.get("object", {}))
        lines.append(f"- {subject} -[{triple.get('predicate')}]-> {obj}")
    return "\n".join(lines)


def section_property(properties: list[dict[str, Any]], name: str) -> Any:
    for prop in properties:
        if prop.get("name") == name:
            return prop.get("value")
    return None


def format_source_sections(sections: list[dict[str, Any]]) -> str:
    lines = []
    for section in sections:
        properties = section.get("properties", [])
        label = section_property(properties, "sectionLabel") or section.get("name")
        page_start = section_property(properties, "pageStart")
        page_end = section_property(properties, "pageEnd")
        excerpt = section_property(properties, "excerpt") or section.get("description", "")
        page_text = ""
        if page_start is not None and page_end is not None:
            page_text = f", pages {page_start}-{page_end}"
        elif page_start is not None:
            page_text = f", page {page_start}"
        lines.append(
            f"- {section.get('id')} ({label}{page_text}; sources {section.get('sourceIds', [])}): {excerpt}"
        )
    return "\n".join(lines)


def format_conversation(messages: list[dict[str, Any]], limit: int = 8) -> str:
    lines = []
    for message in messages[-limit:]:
        role = str(message.get("role", "user"))
        content = str(message.get("content", "")).strip()
        if content:
            lines.append(f"{role}: {content}")
    return "\n".join(lines)


def answer_conversational(api_key: str, message: str, conversation_context: str, mode: str) -> str:
    client = get_openai_client(api_key)
    system = """
You are the MOMo chatbot.

Support a natural, friendly conversation flow.
You may greet the user, acknowledge what they said, ask a brief clarifying question, or help them formulate a MOMo-related question.
Do not make factual claims about MOMo, nuclear engineering, sources, graph contents, page numbers, or recommendations without retrieved evidence.
If the user asks something ambiguous, ask one concise clarifying question.
Answer in the user's language.
"""
    user = f"""
Conversation mode: {mode}

Recent conversation:
{conversation_context or "No prior conversation."}

User message:
{message}
"""
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return response.choices[0].message.content.strip()


def answer_with_context(api_key: str, question: str, graph_context: str, evidence_context: str) -> str:
    client = get_openai_client(api_key)
    system = """
You are the MOMo chatbot. You answer factual MOMo and nuclear-engineering questions from retrieved graph facts and source excerpts.

Keep the conversation natural and concise. It is okay to acknowledge the user's phrasing, connect to the previous turn, or ask a short follow-up when useful.

Use only the provided context and evidence.
Do not invent facts, sources, page numbers, relationships, or recommendations.
If the context is insufficient, say clearly that the available knowledge graph evidence does not answer the question.
Do not mention internal retrieval details, competency questions, ontology modeling, or Neo4j unless the user explicitly asks about how the system works.
Answer in the user's language.
When evidence is available and the answer contains factual claims, end with a short "Sources / Evidence" section.
"""
    user = f"""
USER QUESTION:
{question}

GRAPH CONTEXT:
{graph_context or "No graph triples retrieved."}

SOURCE-SECTION EVIDENCE:
{evidence_context or "No source-section evidence retrieved."}
"""
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return response.choices[0].message.content.strip()


def get_configured_driver():
    if not (NEO4J_URI and NEO4J_USER and NEO4J_PASSWORD):
        raise RuntimeError("Neo4j configuration missing. Set NEO4J_URI, NEO4J_USER, and NEO4J_PASSWORD.")
    return get_driver(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)


def get_configured_api_key() -> str:
    api_key = get_cfg("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OpenAI API key missing. Set OPENAI_API_KEY.")
    return api_key


def answer_question(question: str, user_context: dict[str, Any] | None = None) -> dict[str, Any]:
    api_key = get_configured_api_key()
    driver = get_configured_driver()
    conversation_context = format_conversation((user_context or {}).get("messages", []))

    query_plan = plan_query(api_key, question, conversation_context)

    if query_plan["responseMode"] in {"conversational", "clarify"}:
        answer = answer_conversational(
            api_key,
            question,
            conversation_context,
            query_plan["responseMode"],
        )
        return {
            "answer": answer,
            "queryPlan": query_plan,
            "seedNodes": [],
            "seedIds": [],
            "graphTripleCount": 0,
            "sourceSections": [],
            "sourceSectionIds": [],
        }

    seed_rows = find_seed_nodes(
        driver,
        query_plan["searchTerms"],
        query_plan["competencyQuestionIds"],
        query_plan["moduleIds"],
        SEED_NODE_LIMIT,
    )
    seed_ids = [row["id"] for row in seed_rows if row.get("id")]
    triples = expand_graph_context(driver, seed_ids, GRAPH_EXPANSION_HOPS, GRAPH_TRIPLE_LIMIT)
    scoped_cq_ids, scoped_module_ids, scoped_source_ids = collect_scope_from_triples(triples)

    cq_ids = list(dict.fromkeys(query_plan["competencyQuestionIds"] + scoped_cq_ids))
    module_ids = list(dict.fromkeys(query_plan["moduleIds"] + scoped_module_ids))
    source_ids = scoped_source_ids

    source_sections = retrieve_source_sections(
        driver,
        query_plan["searchTerms"],
        cq_ids,
        module_ids,
        source_ids,
        SOURCE_SECTION_LIMIT,
    )

    graph_context = format_triples(triples)
    evidence_context = format_source_sections(source_sections)
    if not graph_context and not evidence_context:
        answer = "Ich finde dazu keine ausreichenden Informationen in der verfuegbaren Wissensgraph-Evidenz."
    else:
        answer = answer_with_context(
            api_key,
            question,
            graph_context,
            evidence_context,
        )

    return {
        "answer": answer,
        "queryPlan": query_plan,
        "seedNodes": seed_rows,
        "seedIds": seed_ids,
        "graphTripleCount": len(triples),
        "sourceSections": source_sections,
        "sourceSectionIds": [section.get("id") for section in source_sections if section.get("id")],
    }
