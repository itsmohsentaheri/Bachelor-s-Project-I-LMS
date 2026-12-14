# Backend server

The web app accepts PDF textbooks or lecture notes. After upload, Stage 0 extracts chunks; this backend creates embeddings and stores the chunks in a per-document CSV file under `.chunk_store/`. The graph stages retrieve only chunks from that upload. The user chooses a prerequisite knowledge graph (published to Neo4j) or a linear reading path (downloaded as CSV); both return a downloadable CSV.

You can also import an existing graph from the workspace with **Import an existing graph**. Supported formats are the project's exported node CSV (including `temp_id`, `title`, `root`, and optional `prerequisites`), edge-list CSV (`from`/`to` or `source`/`target`), JSON (`nodes` and `edges` arrays), and GraphML. Graph edges point from prerequisite to dependent topic. Imported graphs are checked for malformed endpoints and cycles, then published to Neo4j and made available to the graph viewer, tutor, and quiz. The workspace keeps a normalized CSV download.

## Storage

- **CSV chunk store** (`.chunk_store/<document_id>.csv`, override with `CHUNK_STORE_DIR`) stores uploaded PDF chunks and their embeddings. Reads are cached in memory; cosine search runs in Python. **PostgreSQL** stores ordinary LMS data, and original uploads and generated CSVs are retained as bytes in the `chat_files` table and served through `/api/file` when saved chats reopen.
- **Neo4j** stores versioned learning graphs: course topics, learning atoms, and prerequisite relationships.

Copy the repository root `.env.example` to `.env`, then fill in `DATABASE_URL`, the credentials for your selected provider, and the `NEO4J_*` values. `SOURCE=gapgpt` selects GapGPT for tutor chat and graph generation; `SOURCE=cloudflare` selects Cloudflare Workers AI. GapGPT uses `AGENT_BASE_URL`, `AGENT_API_KEY`, and `AGENT_MODEL`. Cloudflare uses `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AUTH_TOKEN`, and `LLM_MODEL` (tutor chat can override this with `AGENT_CLOUDFLARE_MODEL`). Embeddings have a separate `EMBEDDING_SOURCE` switch (`local`, `gapgpt`, or `cloudflare`). The PostgreSQL user only needs ordinary table access; pgvector and the chunk table are no longer required. Neo4j must be reachable and version 5.23 or newer.

Optionally set `AGENT_TEMPERATURE` and `AGENT_MAX_TOKENS` to customize tutor chat. Set `EMBEDDING_SOURCE=gapgpt` with `GAPGPT_EMBEDDING_MODEL` and `GAPGPT_EMBEDDING_DIMENSIONS=1024` to use GapGPT embeddings. The selected embedding model must support 1,024-dimensional output because the database column is fixed at that size. Changing the embedding provider or model requires regenerating stored chunk embeddings before retrieval will be consistent.

Each agent chat also has a server-side `.agent_chats/<chat_id>/user_path.json` record for graph coverage, evidence-based topic scores, and learning events. Agent tool contracts live in `src/agent/tools`; backend implementations and capability checks live in this server. Set `AGENT_ALLOWED_TOOLS` to a comma-separated allowlist (`read_graph`, `read_db`, `read_user_path`, `read_roadmap_file`, `read_log`, `update_user_path`). If unset, all listed tools are enabled; an empty value disables them. Roadmap and log files are read from the selected chat and document scope when present. See [`user_path.md`](../../agent/tools/user_path.md) for the progress schema and access flow.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install Python dependencies with `uv sync`.
2. Configure the database values and provider credentials in `.env`. Set `SOURCE` to `gapgpt` or `cloudflare`; for GapGPT, provide `AGENT_BASE_URL`, `AGENT_API_KEY`, and `AGENT_MODEL`.
3. Set `EMBEDDING_SOURCE` independently to `gapgpt` or `cloudflare`. GapGPT embeddings use `AGENT_BASE_URL`, `AGENT_API_KEY`, `GAPGPT_EMBEDDING_MODEL`, and `GAPGPT_EMBEDDING_DIMENSIONS=1024`. Cloudflare embeddings default to `@cf/baai/bge-large-en-v1.5`; optionally override this with `CLOUDFLARE_EMBEDDING_MODEL`. No Hugging Face token or local embedding-model download is needed.
4. From this directory, run `npm install` and then `npm start`.
5. Open `http://localhost:3000`. The storage status checks PostgreSQL and Neo4j connectivity; the databases do not need preloaded chunks.

The Python executable is found via `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set `PYTHON` to override it, and `BACHELOR_PROJECT_DIR` if the deployed server is separate from the project source.

## Upload flow

- The endpoint accepts PDFs up to 20 MB.
- The upload chooses an output mode: `knowledge_graph` (default) or `linear`. Both share Stages 0-5 and the same `graph_work/` directory; the knowledge graph continues through prerequisites, validation, and Neo4j (`graph.csv`), while the linear mode runs Stage 9, returns `reading_path.csv`, and publishes its atoms to Neo4j with `mode = "linear"` so the tutor can teach the course chapter by chapter.
- Knowledge-graph courses begin with an adaptive onboarding interview. The resulting profile builds a personalized chapter plan from the published atoms, then teaching follows the same chapter flow as linear mode.
- The stage code extracts page-aware chunks. This backend embeds and stores them in `.chunk_store/<sha256>.csv`, then scopes graph retrieval to that PDF's SHA-256 document ID.
- Graph checkpoints and LLM caches are kept in `.graph_jobs/`, isolated by a fingerprint of the PDF contents and upload metadata. Re-uploading the same file resumes from saved checkpoints and rewrites the same chunk CSV. CSV keeps the chunks; Neo4j keeps the graph; the user receives the CSV download.
- If PostgreSQL or Neo4j is unavailable, the request fails before any LLM calls.
