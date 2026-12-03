# Backend server

The web app accepts PDF textbooks or lecture notes. After upload, Stage 0 extracts chunks; this backend creates embeddings and stores the chunks in PostgreSQL/pgvector. The graph stages retrieve only chunks from that upload. The backend returns a downloadable CSV and saves the generated graph in Neo4j.

## Storage

- **PostgreSQL + pgvector** stores ordinary LMS data and uploaded PDF chunks with their embeddings. The backend creates the chunk table and index when needed.
- **Neo4j** stores versioned learning graphs: course topics, learning atoms, and prerequisite relationships.

Set `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AUTH_TOKEN`, and the `NEO4J_*` values in the repository root `.env` file. The PostgreSQL user needs permission to create the pgvector extension and chunk table, and to insert and query rows. Neo4j must be reachable and version 5 or newer.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install Python dependencies with `uv sync`.
2. Configure `DATABASE_URL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AUTH_TOKEN`, and `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE` in `.env`.
3. The first upload downloads the `BAAI/bge-large-en-v1.5` embedding model (about 1.3 GB).
4. From this directory, run `npm install` and then `npm start`.
5. Open `http://localhost:3000`. The storage status checks PostgreSQL and Neo4j connectivity; the databases do not need preloaded chunks.

The Python executable is found via `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set `PYTHON` to override it, and `BACHELOR_PROJECT_DIR` if the deployed server is separate from the project source.

## Upload flow

- The endpoint accepts PDFs up to 20 MB.
- The stage code extracts page-aware chunks. This backend embeds and stores them in PostgreSQL, then scopes graph retrieval to that PDF's SHA-256 document ID.
- Graph checkpoints and LLM caches are kept in `.graph_jobs/`, isolated by a fingerprint of the PDF contents and upload metadata. Re-uploading the same file resumes from saved checkpoints and skips chunks already embedded in PostgreSQL. PostgreSQL keeps the chunks; Neo4j keeps the graph; the user receives the CSV download.
- If PostgreSQL or Neo4j is unavailable, the request fails before any LLM calls.
