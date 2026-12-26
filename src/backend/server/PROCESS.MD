# Backend: request and worker flow

## Request routing

`index.js` creates the HTTP server and injects runtime dependencies into `http/router.js`. The route handler dispatches API requests, or serves files from an explicit path allowlist. Unknown static paths return 404; unsupported HTTP methods return 405. Keep route behavior in `http/router.js` and worker/process configuration in `config.js` and `runtime/python.js` when adding endpoints.

## PDF request

1. `POST /api/process` checks request metadata and enforces the 20 MB body limit.
2. The server creates a stable document hash and an upload-metadata fingerprint, persists the PDF and job manifest, and determines whether a previous job can resume.
3. `workers/process_graph.py` checks configuration and storage, extracts page-aware chunks, creates embeddings, stores chunks, and invokes graph-stage functions for the requested output mode.
4. JSON progress lines update the Node job record. A successful worker writes a CSV; the server persists the result and sends it to the browser.
5. `GET /api/progress` returns the in-memory status trail and elapsed time. Persistent checkpoints support a later retry, but the current polling record is process memory.

## Tutor and course request

The `/api/agent/*` routes validate JSON and document/chat identifiers, then pass a scoped request to `tutor/agent_chat.py`. That worker authorizes the selected document, dispatches the requested chat, graph, outline, quiz, roadmap, onboarding, teaching, or assessment action, and emits JSON. `tutor/agent_tools.py` mediates any model tool calls; `persistence/user_path.py` persists progress for the selected chat/document.

## Import and file routes

`/api/graph-upload` bounds and decodes the uploaded bytes before invoking the graph importer. `/api/file` delegates stored file reads and writes to `workers/stored_files.py`. `/api/graph-download` serves normalized import output. The browser-visible routes and data ownership are summarized in `README.md`.
