# MOMo Chatbot

This chatbot supports natural conversation about MOMo. Factual answers are grounded in the MOMo knowledge graph and retrieved source evidence. If the graph evidence does not cover a question, the chatbot should say so instead of filling gaps.

The project has two interfaces over the same RAG pipeline:

- `app.py`: Streamlit chat UI
- `api.py`: FastAPI wrapper for external clients such as the React-based Atomondo Assistant

The shared RAG implementation lives in `rag.py`.

## Required Environment Variables

```text
NEO4J_URI=neo4j://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=...
NEO4J_DATABASE=neo4j
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
CORS_ORIGINS=*
```

`NEO4J_DATABASE`, `OPENAI_MODEL`, and `CORS_ORIGINS` are optional. `CORS_ORIGINS` can be a comma-separated list, for example `http://localhost:3000,https://assistant.example.com`.

The app also reads `.streamlit/secrets.toml` and `neo4j_instnace.txt` as local fallback config files. Aura credential downloads may use `NEO4J_USERNAME` instead of `NEO4J_USER`; the app maps that key automatically.

## Install

```powershell
pip install -r requirements.txt
```

## Run Streamlit

```powershell
streamlit run app.py
```

You can also double-click `run.bat`.

## Run FastAPI

```powershell
uvicorn api:app --reload
```

The API will be available at `http://127.0.0.1:8000`.

## API Endpoints

```text
GET /health
POST /chat
```

Example request:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/chat -ContentType "application/json" -Body '{"message":"What does MOMo know about reactor deployment?"}'
```

Example request body:

```json
{
  "message": "What does MOMo know about reactor deployment?",
  "context": {
    "interests": ["deployment"],
    "competencyLevel": "beginner"
  }
}
```

Current response body:

```json
{
  "answer": "..."
}
```

The optional `context` field is accepted for the future Atomondo user context, but the current RAG logic remains unchanged and does not use it yet.

## Prepare The Graph

From the parent project repository:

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
