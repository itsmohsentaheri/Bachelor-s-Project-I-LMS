# Teacher Agent web frontend

This folder contains the Node.js web app for uploading a PDF textbook or lecture notes and downloading the generated course outline. It uses the Bachelor-s-Project-I-LMS Python package from the repository root.

## Run locally

Install Python 3.12 or newer and Node.js. From the repository root, install the Python dependencies with `uv sync` and set `OPENROUTER_API_KEY` in the root `.env` file. Then run `npm start` from this folder and open `http://localhost:3000`.

The app accepts PDF uploads up to 20 MB. Processing can take several minutes and returns the syllabus outline as Markdown. Later learning graph stages require separate database and pipeline setup.