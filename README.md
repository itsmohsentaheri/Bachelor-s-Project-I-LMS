# Bachelor's Project I — LMS

An LLM-powered learning-management project that builds a prerequisite knowledge graph from course material grounded in textbook chunks stored in PostgreSQL with pgvector.

## Layout

- `src/frontend/` contains the browser interface.
- `src/backend/server/` contains the Node.js web server, its Python processing helpers, and server setup instructions.
- `src/agent/gen_graph/knowledge_graph/` contains the Python graph pipeline package.
- `src/agent/gen_graph/simulate_kg.py` replays saved graph checkpoints against an in-memory Neo4j simulation.
- `src/data/courses/` contains course outlines; `src/data/prompts/` contains LLM prompt templates.
- `src/data/graph_runs/` contains saved graph checkpoints and review artifacts.
- `src/data/neo4j_simulation/` contains offline simulation outputs.

The pipeline package is organized into `graph/` (pipeline stages and Neo4j publishing), `db/` (PostgreSQL and vector search), `llm/` (LLM client and schemas), and `tests/`. The ingestion notebook is in `src/agent/gen_graph/knowledge_graph/scripts/chunk.ipynb`.

## Storage

- PostgreSQL with pgvector stores source `book_chunks` used for retrieval.
- Neo4j stores versioned graphs with topic, atom, and prerequisite relationships.

## Setup

Install Python dependencies from the repository root with `uv sync`; the embedding stack can be installed with `uv pip install sentence-transformers`. Configure `DATABASE_URL`, `OPENROUTER_API_KEY`, and the `NEO4J_*` values in the root `.env` file.

For the web server, follow `src/backend/server/README.md`. Its Node package and start script live in `src/backend/server/`.
