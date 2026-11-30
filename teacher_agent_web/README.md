# File workspace

The web app accepts PDF textbooks or lecture notes. After upload, choose the document type, enter the course name, and select **Build learning graph**. The server passes the PDF through syllabus extraction and the graph pipeline, then returns the generated node graph as a downloadable CSV.

## Run locally

Requirements: Node.js and Python 3.12 or newer. From `script/Bachelor-s-Project-I-LMS`, install the Python project's dependencies with `uv sync` and set `OPENROUTER_API_KEY` in that project's `.env` file. Start the web app from this directory with `npm start` and open `http://localhost:3000`.

After cloning this repository, initialize the Python project with `git submodule update --init --recursive`. The upload endpoint accepts PDF files up to 20 MB. Processing runs on the server and can take several minutes. Each request's graph checkpoints are isolated in a temporary directory and removed after processing.
