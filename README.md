# Bachelor's Project I — LMS

An LLM-powered learning-management backend: turn a course PDF (textbook or lecture
notes) into a prerequisite **knowledge graph** of atomic learning units, grounded in
book chunks stored in a pgvector database.

## Layout

| Path | What it is |
| --- | --- |
| `src/bachelor_s_project_i_lms/` | The Python package — the graph-building pipeline |
| `teacher_agent_web/` | Teacher Agent web app: upload a course PDF, get the learning graph (CSV + Neo4j). See [its README](teacher_agent_web/README.md) |
| `src/bachelor_s_project_i_lms/scripts/chunk.ipynb` | Book ingestion notebook: chunk + embed a book PDF into the `book_chunks` table |

### The package

- `graph/` — the pipeline: syllabus extraction, topic decomposition, prerequisite
  edges, atom metadata, cross-chapter edges, validation, review, freeze. The frozen
  graph is published to Neo4j (`neo4j_store.py`).
- `db/` — PostgreSQL: the `book_chunks` vector store (`vector_search.py`), ORM
  session/models, the append-only event log, and `schema.sql` (the tutor runtime
  tables: items, learners, node_state, events).
- `llm/` — the OpenRouter client with Pydantic-validated outputs.
- `courses/` — course outline `.md` files (the pipeline's input contract).
- `tests/` — pytest suite (`pytest.ini` sets `pythonpath = src`).

## Storage

- **PostgreSQL + pgvector** — `book_chunks` (the retrieval source) and the tutor
  runtime tables.
- **Neo4j** — the generated knowledge graph: `(:GraphVersion)`, `(:Topic)`,
  `(:Atom)` nodes and `[:HAS_TOPIC]`, `[:IN_TOPIC]`, `[:PREREQUISITE_OF]`
  relationships; one frozen `:GraphVersion` per built graph.

## Setup

```bash
uv sync                                # Python dependencies
uv pip install sentence-transformers   # embedding stack used by the pipeline
pytest                                 # test suite
```

Set in the repo root `.env`: `DATABASE_URL` (the pgvector database the ingestion
notebook fills), `OPENROUTER_API_KEY` (LLM calls) and the `NEO4J_*` variables
(`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`).

For the web app (upload a course PDF, download the graph CSV, graph stored in
Neo4j), see [teacher_agent_web/README.md](teacher_agent_web/README.md).
