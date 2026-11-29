# Teacher Agent web frontend

Upload a PDF textbook or lecture notes, select the document type, enter its course name, and build a learning graph. The app runs the Bachelor-s-Project-I-LMS syllabus and graph pipeline against the uploaded PDF and downloads the graph nodes as CSV.

## Run locally

Requirements: Node.js, Python 3.12+, and `uv`. From the repository root, run `uv sync` and set `OPENROUTER_API_KEY` in `.env`. Then run `npm start` from this folder and open `http://localhost:3000`.

PDF uploads are limited to 20 MB. Graph generation can take several minutes. Each request stores graph checkpoints in a temporary directory that is removed after processing.