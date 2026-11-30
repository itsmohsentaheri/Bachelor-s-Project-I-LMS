# Teacher Agent web app

The web app accepts PDF textbooks or lecture notes. After upload, choose the document type, enter the course name, and select **Build learning graph**. The PDF is used to extract the course outline; the graph itself is built from the **book chunks already stored in your pgvector database** (`book_chunks`, populated by `chunk.ipynb`), retrieved with the project's real embedding model (`BAAI/bge-large-en-v1.5`). The server returns the generated node graph as a downloadable CSV.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install the Python project's dependencies: `uv sync`, plus the embedding stack: `uv pip install sentence-transformers`.
2. Set `OPENROUTER_API_KEY` **and** `DATABASE_URL` in the repository root's `.env` file. `DATABASE_URL` must point at the pgvector database that `chunk.ipynb` filled (the same URL the notebooks use).
3. The first graph build downloads the embedding model (~1.3 GB) into your HuggingFace cache; later runs load it from cache.
4. From this directory (`teacher_agent_web`), run `npm install` then `npm start`.
5. Open `http://localhost:3000`. The page shows a **database status** line; it must say "Database ready" before an upload can be processed.

The Python executable is found via the `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set the `PYTHON` environment variable to override it, and `BACHELOR_PROJECT_DIR` to point at the Bachelor project folder if the web app is deployed separately from it.

Notes:

- The upload endpoint accepts PDF files up to 20 MB.
- Processing runs on the server and can take several minutes (many LLM calls).
- Each request's graph checkpoints and LLM caches are isolated in a temporary directory and removed after processing; nothing is written into the repository's committed course checkpoints.
- The job only **reads** `book_chunks` (and never appends to `events`); each search embeds the query with the same model the notebooks used, so vectors are compatible.
- If `DATABASE_URL` is missing, unreachable, or `book_chunks` is empty, uploads fail fast with a specific message — before any LLM call is spent.
