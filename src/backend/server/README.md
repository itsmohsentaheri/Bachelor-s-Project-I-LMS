# Backend server

The web app accepts PDF textbooks or lecture notes. After upload, Stage 0 extracts chunks; this backend creates embeddings and stores the chunks in PostgreSQL/pgvector. The graph stages retrieve only chunks from that upload. The user chooses a prerequisite knowledge graph (published to Neo4j) or a linear reading path (downloaded as CSV); both return a downloadable CSV.

## Storage

- **PostgreSQL + pgvector** stores ordinary LMS data and uploaded PDF chunks with their embeddings. The backend creates the chunk table and index when needed.
- **Neo4j** stores versioned learning graphs: course topics, learning atoms, and prerequisite relationships.

Set `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AUTH_TOKEN`, and the `NEO4J_*` values in the repository root `.env` file. Graph generation, tutor chat, and PDF embeddings use Cloudflare Workers AI. The PostgreSQL user needs permission to create the pgvector extension and chunk table, and to insert and query rows. Neo4j must be reachable and version 5 or newer.

Optionally set `AGENT_MODEL`, `AGENT_TEMPERATURE`, and `AGENT_MAX_TOKENS` to customize tutor chat. The agent uses the same Cloudflare token and account by default; set `AGENT_CLOUDFLARE_ACCOUNT_ID` only if it should use another Cloudflare account.

Each agent chat also has a server-side `.agent_chats/<chat_id>/user_path.json` record for graph coverage, evidence-based topic scores, and learning events. Agent tool contracts live in `src/agent/tools`; backend implementations and capability checks live in this server. Set `AGENT_ALLOWED_TOOLS` to a comma-separated allowlist (`read_graph`, `read_db`, `read_user_path`, `read_roadmap_file`, `read_log`, `update_user_path`). If unset, all listed tools are enabled; an empty value disables them. Roadmap and log files are read from the selected chat and document scope when present. See [`user_path.md`](../../agent/tools/user_path.md) for the progress schema and access flow.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install Python dependencies with `uv sync`.
2. Configure `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AUTH_TOKEN`, and `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE` in `.env`.
3. PDF chunk embeddings and graph-generation LLM calls use Cloudflare Workers AI with `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_AUTH_TOKEN`. Embeddings default to `@cf/baai/bge-large-en-v1.5`; optionally override this with `CLOUDFLARE_EMBEDDING_MODEL`. No Hugging Face token or local embedding-model download is needed.
4. From this directory, run `npm install` and then `npm start`.
5. Open `http://localhost:3000`. The storage status checks PostgreSQL and Neo4j connectivity; the databases do not need preloaded chunks.

The Python executable is found via `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set `PYTHON` to override it, and `BACHELOR_PROJECT_DIR` if the deployed server is separate from the project source.

## Upload flow

- The endpoint accepts PDFs up to 20 MB.
- The upload chooses an output mode: `knowledge_graph` (default) or `linear`. Both share Stages 0-5 and the same `graph_work/` directory; the knowledge graph continues through prerequisites, validation, and Neo4j (`graph.csv`), while the linear mode runs Stage 9 and returns `reading_path.csv`.
- The stage code extracts page-aware chunks. This backend embeds and stores them in PostgreSQL, then scopes graph retrieval to that PDF's SHA-256 document ID.
- Graph checkpoints and LLM caches are kept in `.graph_jobs/`, isolated by a fingerprint of the PDF contents and upload metadata. Re-uploading the same file resumes from saved checkpoints and skips chunks already embedded in PostgreSQL. PostgreSQL keeps the chunks; Neo4j keeps the graph; the user receives the CSV download.
- If PostgreSQL or Neo4j is unavailable, the request fails before any LLM calls.
