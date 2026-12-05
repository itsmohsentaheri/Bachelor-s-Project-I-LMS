# Bachelor's Project I — LMS

An LLM-powered learning-management project that turns a PDF textbook or lecture
notes into a structured course graph grounded in chunks stored in PostgreSQL
with pgvector. Each upload produces one of two outputs:

- **Prerequisite knowledge graph** — topics and learning atoms connected by
  `PREREQUISITE_OF` edges and published to Neo4j for request-driven traversal.
- **Linear reading path** — the same topics and atoms walked in the book's
  table-of-contents order, exported as CSV/JSON for sequential reading.

## Layout

- `src/frontend/` contains the browser interface.
- `src/backend/server/` contains the Node.js web server, its Python processing helpers, and server setup instructions.
- `src/agent/gen_graph/knowledge_graph/` contains the Python graph pipeline package.
- `src/data/courses/` contains course outlines. Each LLM prompt template is stored beside its stage implementation.
- `src/data/graph_runs/` contains saved graph checkpoints and review artifacts.
- `src/data/neo4j_simulation/` contains offline simulation outputs.

The pipeline package contains ten numbered stage directories in `stages/`; each
has its code and a `README.md`. Stage 0 chunks each uploaded PDF, then the
backend stores its chunks and embeddings in PostgreSQL. Shared PostgreSQL code
is in `db/`, LLM support is in `llm/`, and automated checks are in `tests/`.

## Output modes

Stages 0-5 are shared by both modes: PDF chunking, outline extraction, topic
decomposition, and atom metadata.

- **Knowledge graph** (`--mode knowledge_graph`, default): Stages 6-8 find
  prerequisites, add cross-branch links, validate the graph, and publish a
  versioned graph to Neo4j. The download is `<course>-graph.csv`.
- **Linear reading path** (`--mode linear`): Stage 9
  (`stages/stage_09_linear_traversal/`) walks the same tree in document order
  and writes `reading_path.json` plus `<course>-reading-path.csv`.

The web UI exposes this choice as an **Output** selector. Because both modes
share `graph_work/`, switching modes for the same PDF reuses the already
generated chunks, outline, tree, and atoms.

## Storage

- PostgreSQL stores ordinary LMS data and uploaded PDF chunks with pgvector embeddings used for retrieval.
- Neo4j stores versioned knowledge graphs with topic, atom, and prerequisite relationships. The linear mode does not publish a prerequisite graph, but topic and atom nodes carry `toc_order` so a published graph can be re-read in reading order.

## Setup

Copy `.env.example` to `.env`, fill in the database credentials and the API credentials for your selected provider, then install Python dependencies from the repository root with `uv sync`. Set `SOURCE=gapgpt` or `SOURCE=cloudflare` to choose the tutor and graph-generation API. Set `EMBEDDING_SOURCE` separately to choose the embedding provider; GapGPT embedding models must produce 1,024 dimensions for the existing database schema. Switching embedding models requires regenerating stored chunk embeddings. Keep real credentials in `.env`; do not add them to `.env.example`.

For the web server, follow `src/backend/server/README.md`. Its Node package and start script live in `src/backend/server/`.
