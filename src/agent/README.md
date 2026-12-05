# Agent code

The graph agent lives in `gen_graph/knowledge_graph/`. Its runtime flow is orchestrated by `src/backend/server/process_graph.py`; implementation and guide are together in each numbered directory under `knowledge_graph/stages/`. Stage 0 extracts PDF chunks; the backend embeds and saves them to PostgreSQL before the syllabus and graph stages run.

Supporting code is grouped by role inside the package: `stages/` contains ordered processing stages, `db/` contains PostgreSQL models and sessions, and `llm/` contains request handling and response schemas. Automated checks are in `tests/`.

The tutor's model-facing tool contracts are in `tools/`. The backend owns tool permissions and implementations, including document-scoped database access and per-chat files. The `user_path.json` progress record and read/update behavior are described in [`tools/user_path.md`](tools/user_path.md).

Stages 0-5 are shared. The user then chooses either the prerequisite knowledge graph (Stages 6-8) or the linear reading path (Stage 9, `stages/stage_09_linear_traversal/`).

For a PDF upload, the backend chunks the uploaded file and stores those chunks and embeddings in PostgreSQL. The graph stages retrieve only that PDF's chunks; the server returns a downloadable CSV and stores the graph in Neo4j. It keeps the uploaded PDF, course outline, graph checkpoints, and LLM response caches in `.graph_jobs/`, keyed by the file's content hash and upload metadata. Uploading the same file again resumes from saved stages and already-stored chunks. See `knowledge_graph/stages/stage_08_review_publish/README.md` for the complete output list and CSV columns.
