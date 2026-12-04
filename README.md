# Bachelor's Project I — LMS

An LLM-powered learning-management project that builds a prerequisite knowledge graph from course material grounded in textbook chunks stored in PostgreSQL with pgvector.

## Layout

- `src/frontend/` contains the browser interface.
- `src/backend/server/` contains the Node.js web server, its Python processing helpers, and server setup instructions.
- `src/agent/gen_graph/knowledge_graph/` contains the Python graph pipeline package.
- `src/data/courses/` contains course outlines. Each LLM prompt template is stored beside its stage implementation.
- `src/data/graph_runs/` contains saved graph checkpoints and review artifacts.
- `src/data/neo4j_simulation/` contains offline simulation outputs.

The pipeline package contains ten numbered stage directories in `stages/`; each has its code and a `README.md`. Stage 0 chunks each uploaded PDF, then the backend stores its chunks and embeddings in PostgreSQL. Shared PostgreSQL code is in `db/`, LLM support is in `llm/`, and automated checks are in `tests/`.

The user chooses one of two outputs per upload: the prerequisite knowledge graph (Stages 6-8, published to Neo4j) or the linear reading path (Stage 9, table-of-contents order exported as CSV/JSON).

## Storage

- PostgreSQL stores ordinary LMS data and uploaded PDF chunks with pgvector embeddings used for retrieval.
- Neo4j stores versioned graphs with topic, atom, and prerequisite relationships.

## Setup

Install Python dependencies from the repository root with `uv sync`; the embedding stack can be installed with `uv pip install sentence-transformers`. Configure `DATABASE_URL`, `OPENROUTER_API_KEY`, and the `NEO4J_*` values in the root `.env` file. To use a locally downloaded embedding model instead of the default Hugging Face download, set `EMBEDDING_MODEL_NAME` to its directory (for example `models/bge-large-en-v1.5`).

For the web server, follow `src/backend/server/README.md`. Its Node package and start script live in `src/backend/server/`.
