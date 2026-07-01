# MOMo Ontology Chatbot

This chatbot answers from the Neo4j graph derived from the ontology wiki. The wiki remains the gold standard; the chatbot is a downstream retrieval interface.

## Prepare The Graph

From the repository root:

```powershell
npm run export:json
npm run export:neo4j
cypher-shell -u neo4j -p YOUR_PASSWORD -f export/ontology.neo4j.cypher
```

For Neo4j Aura or another remote database, add the URI:

```powershell
cypher-shell -a neo4j+s://YOUR_HOST.databases.neo4j.io -u neo4j -p YOUR_PASSWORD -f export/ontology.neo4j.cypher
```

The Cypher export is batched with `UNWIND` parameters for Aura-friendly loading. It should be loaded with `cypher-shell -f` when possible; pasting into Neo4j Browser works, but command-line loading is usually more reliable for larger graph exports.

## Configure

Set environment variables or Streamlit secrets:

```text
NEO4J_URI=neo4j://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=...
NEO4J_DATABASE=neo4j
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
```

The app also reads `chatbot/neo4j_instnace.txt` as a local fallback config file. Streamlit secrets and environment variables take priority over this file. Supported keys include:

```text
NEO4J_URI=...
Username=...
Password=...
NEO4J_DATABASE=neo4j
OPENAI_API_KEY=...
OPENAI_MODEL=...
```

A bare Aura host line containing `databases.neo4j.io` is accepted and converted to a `neo4j+s://...` URI.

Aura credential downloads may use `NEO4J_USERNAME` instead of `NEO4J_USER`, and may set `NEO4J_DATABASE` to the instance ID. The chatbot accepts that format.

## Run

Double-click:

```text
chatbot/run.bat
```

Or run manually:

```powershell
pip install -r chatbot/requirements.txt
streamlit run chatbot/app.py
```

## Graph Contract

The app is tailored to the labels created by `scripts/export-neo4j-cypher.ts`:

- `Ontology`
- `Module`
- `Class`
- `Relation`
- `Attribute`
- `RelationAttribute`
- `CompetencyQuestion`
- `Instance`
- `InstanceProperty`
- `SourceRef`

It retrieves graph neighborhoods and source-section instances, then answers only from that context.
