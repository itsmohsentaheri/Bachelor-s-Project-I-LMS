# Teacher Agent web app

The web app accepts PDF textbooks or lecture notes. After upload, choose the document type, enter the course name, and select **Build learning graph**. The server passes the PDF through syllabus extraction and the graph pipeline, then returns the generated node graph as a downloadable CSV.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install the Python project's dependencies: `uv sync`.
2. Set `OPENROUTER_API_KEY` in the repository root's `.env` file.
3. From this directory (`teacher_agent_web`), run `npm install` then `npm start`.
4. Open `http://localhost:3000`.

The Python executable is found via the `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set the `PYTHON` environment variable to override it, and `BACHELOR_PROJECT_DIR` to point at the Bachelor project folder if the web app is deployed separately from it.

Notes:

- The upload endpoint accepts PDF files up to 20 MB.
- Processing runs on the server and can take several minutes (many LLM calls).
- Each request's graph checkpoints and LLM caches are isolated in a temporary directory and removed after processing; nothing is written into the repository's committed course checkpoints.
- The job uses no database: the shared `DATABASE_URL` is never opened from this path.
