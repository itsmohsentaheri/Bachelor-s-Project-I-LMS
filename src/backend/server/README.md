# Backend web server

This directory contains the Node.js HTTP server and the Python workers it launches. The server delivers the static frontend, validates API requests, invokes graph and tutor workers, stores files, and reports job progress. Graph-building and learner-assessment logic live under `src/agent/`.

## Modules

- `index.js` composes the modules and starts the HTTP server; `config.js` resolves project paths and Python.
- `http/` handles routing, HTTP helpers, and the static asset allowlist.
- `jobs/` handles PDF uploads and tracks processing progress.
- `runtime/python.js` invokes Python workers and reads their responses.
- `workers/` contains the Python entry points for PDF processing, graph import, stored files, storage checks, and course deletion.
- `tutor/` bridges learning requests to the agent and authorizes model tools.
- `persistence/` stores chat-scoped learner progress and activity.

## Setup

Requirements are Node.js and Python 3.12 or newer. From the repository root, install Python dependencies with `uv sync`. Copy `.env.example` to `.env` and configure the database and provider values needed for your selected workflow. From this directory run `npm install` once, then `npm start`; the default address is `http://localhost:3000`.

`PYTHON` selects a Python executable explicitly. `BACHELOR_PROJECT_DIR` points to the repository root when the server is deployed separately. Graph/text generation uses `SOURCE=gapgpt|cloudflare`; embeddings independently use `EMBEDDING_SOURCE=local|gapgpt|cloudflare`. Set `LMS_STORAGE=sqlite` to store uploaded files and agent events in `.local_data/lms.sqlite3`, or use `LMS_STORAGE=postgres` with `DATABASE_URL`. Neo4j still stores graphs. SQLite starts empty; existing PostgreSQL files and events are not migrated. Back up the local database to retain uploaded files. Configure Neo4j and provider credentials in `.env`. Do not put live secrets in tracked files.

Uploaded chunks are stored as CSV under `.chunk_store/` by default (override with `CHUNK_STORE_DIR`). Original uploads and generated files are persisted through the `chat_files` PostgreSQL table. Neo4j stores versioned course graphs. Resumable pipeline work is isolated under `.graph_jobs/`; graph imports are exported under `.graph_imports/`; per-chat learner state is under `.agent_chats/`.

Learner chat, onboarding, interactive lesson and assessment requests and responses are recorded in `.local_data/learning_history.sqlite3`, in the `learning_activity` table. Records include the chat and document IDs, action, submitted messages or answers, and available question, atom, chapter and lesson context. Assessment starts retain their questions even after the active test is removed; submission records retain the pre-submission context. This is local server data and should be backed up and protected as sensitive learner information. Existing interactions that were not saved cannot be reconstructed.

After an assessment, the journal also builds `.agent_chats/<chat>/documents/<document>/learning-progress.json` with all recorded scored attempts and available question and topic scores. The file is downloadable from Files and the course files dialog; the teaching assistant uses recent attempts for context. It is scoped to a chat and document and contains sensitive learner data.

## API surface

- `POST /api/process` processes a PDF; `GET /api/progress?id=...` reads its in-memory job state.
- `POST /api/graph-upload` imports a graph; `GET|HEAD /api/graph-download?id=...` downloads a normalized import export.
- `POST /api/file?id=...&kind=source` stores a PDF; `GET|HEAD /api/file?...` retrieves saved source or result files.
- `POST /api/agent/chat`, `/graph`, `/quiz`, `/roadmap`, and `/outline` dispatch agent requests; `GET|HEAD /api/agent/quiz-report` downloads a report.
- `GET|HEAD /api/database-status` runs the storage preflight.

Request bodies and file sizes are bounded by the server. Agent endpoints validate document IDs and require valid chat IDs for chat-scoped operations. Tool permissions and argument validation are enforced by the backend, not by the frontend. See [`PROCESS.MD`](PROCESS.MD), [`GENGRAPH.MD`](GENGRAPH.MD), and [`TOOLS.MD`](TOOLS.MD) for technical details.

## Checks

From the repository root, run `uv run pytest` for the Python suite and `node --test src/backend/server/tests/*.test.cjs` for server and integration tests.
