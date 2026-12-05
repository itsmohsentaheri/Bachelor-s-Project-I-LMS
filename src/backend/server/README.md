# Backend server

The web app accepts PDF textbooks or lecture notes. After upload, Stage 0 extracts chunks; this backend creates embeddings and stores the chunks in PostgreSQL/pgvector. The graph stages retrieve only chunks from that upload. The user chooses a prerequisite knowledge graph (published to Neo4j) or a linear reading path (downloaded as CSV); both return a downloadable CSV.

## Storage

- **PostgreSQL + pgvector** stores ordinary LMS data and uploaded PDF chunks with their embeddings. The backend creates the chunk table and index when needed.
- **Neo4j** stores versioned learning graphs: course topics, learning atoms, and prerequisite relationships.

Set `DATABASE_URL` and the `NEO4J_*` values in the repository root `.env` file. The graph stages call an OpenAI-compatible LLM endpoint: either Cloudflare Workers AI (`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_AUTH_TOKEN`) or any provider configured with `BASE_URL` + `OPENROUTER_API_KEY` (for example OpenRouter). The PostgreSQL user needs permission to create the pgvector extension and chunk table, and to insert and query rows. Neo4j must be reachable and version 5 or newer.

The tutor agent can use a separate OpenAI-compatible provider. Set `AGENT_BASE_URL`, `AGENT_API_KEY` (or `AGENT_API_TOKEN`), and `AGENT_MODEL` in the repository root `.env`; optionally set `AGENT_TEMPERATURE` and `AGENT_MAX_TOKENS`. If those are blank, the agent uses the graph-generation provider settings above. For a separate Cloudflare account, set `AGENT_CLOUDFLARE_ACCOUNT_ID` too.

Each agent chat also has a server-side `.agent_chats/<chat_id>/user_path.json` record for graph coverage, evidence-based topic scores, and learning events. Agent tool contracts live in `src/agent/tools`; backend implementations and capability checks live in this server. Set `AGENT_ALLOWED_TOOLS` to a comma-separated allowlist (`read_graph`, `read_db`, `read_user_path`, `read_roadmap_file`, `read_log`, `update_user_path`). If unset, all listed tools are enabled; an empty value disables them. Roadmap and log files are read from the selected chat and document scope when present. See [`user_path.md`](../../agent/tools/user_path.md) for the progress schema and access flow.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install Python dependencies with `uv sync`.
2. Configure `DATABASE_URL`, the graph LLM endpoint (`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_AUTH_TOKEN`, or `BASE_URL` + `OPENROUTER_API_KEY`), the optional agent endpoint (`AGENT_BASE_URL`, `AGENT_API_KEY`, `AGENT_MODEL`), and `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE` in `.env`.
3. The embedding model defaults to `BAAI/bge-large-en-v1.5` (about 1.3 GB, downloaded on first use). To use a local copy, set `EMBEDDING_MODEL_NAME` in `.env` to its directory, for example `models/bge-large-en-v1.5`; relative paths are resolved from the repository root.
4. From this directory, run `npm install` and then `npm start`.
5. Open `http://localhost:3000`. The storage status checks PostgreSQL and Neo4j connectivity; the databases do not need preloaded chunks.

The Python executable is found via `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set `PYTHON` to override it, and `BACHELOR_PROJECT_DIR` if the deployed server is separate from the project source.

## Upload flow

- The endpoint accepts PDFs up to 20 MB.
- The upload chooses an output mode: `knowledge_graph` (default) or `linear`. Both share Stages 0-5 and the same `graph_work/` directory; the knowledge graph continues through prerequisites, validation, and Neo4j (`graph.csv`), while the linear mode runs Stage 9 and returns `reading_path.csv`.
- The stage code extracts page-aware chunks. This backend embeds and stores them in PostgreSQL, then scopes graph retrieval to that PDF's SHA-256 document ID.
- Graph checkpoints and LLM caches are kept in `.graph_jobs/`, isolated by a fingerprint of the PDF contents and upload metadata. Re-uploading the same file resumes from saved checkpoints and skips chunks already embedded in PostgreSQL. PostgreSQL keeps the chunks; Neo4j keeps the graph; the user receives the CSV download.
- If PostgreSQL or Neo4j is unavailable, the request fails before any LLM calls.
