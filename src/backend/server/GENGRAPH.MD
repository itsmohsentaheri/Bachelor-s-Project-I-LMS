# Backend: graph processing integration

The backend accepts graph work and coordinates the pipeline. Graph algorithms and data modeling belong to `src/agent/gen_graph/knowledge_graph/`; see [`src/agent/GENGRAPH.MD`](../../agent/GENGRAPH.MD).

## PDF job lifecycle

`POST /api/process` validates the content type, selected document kind, output mode, and course name. The server streams the request into a bounded buffer, computes a SHA-256 content ID and a job fingerprint from the file plus metadata, and writes the source and manifest under `.graph_jobs/<fingerprint>/`. If a matching input and manifest exist, processing can resume from saved checkpoints. A job ID allows the frontend to poll `GET /api/progress`.

`POST /api/process/pause?id=<job-id>` stops the active processor. Resuming uploads the saved PDF again and uses the existing checkpoints; work after the most recent checkpoint may be repeated. The browser must remain open while a job is running to receive and register its completed result. After a reload, an interrupted job can be resumed from the library.

The Node process launches `workers/process_graph.py` with the PDF, output path, kind, course name, and mode. The worker emits newline-delimited JSON progress events on stdout and a structured `GRAPH_ERROR` on failure. The server updates job state, stores the resulting CSV and source where a valid chat ID is present, and returns the CSV with `X-Document-Id` and `X-Result-Url` headers.

## Modes and storage

- `knowledge_graph` runs the shared stages and then prerequisite discovery, cross-branch links, and validation. It publishes the linear graph first (atoms only, no drawn edges) and stores the prerequisite candidates as `CANDIDATE_PREREQUISITE_OF`; onboarding later selects the learner's goal-relevant induced subgraph from those candidates.
- `linear` builds the table-of-contents reading path and publishes linear atoms to Neo4j.
- Imported graphs arrive through `POST /api/graph-upload`; `import_graph.py` normalizes supported formats, rejects invalid endpoints/cycles, and writes a normalized CSV export.

The chunk store is CSV-backed and scoped by the document content hash. PostgreSQL holds ordinary LMS/file records; Neo4j holds published graph versions. The backend checks required services before expensive processing. The graph worker's stages, checkpoint data, and output contract are described in the agent graph documentation.
