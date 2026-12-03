# Agent code

The graph agent lives in `gen_graph/knowledge_graph/`. Its runtime flow is orchestrated by `src/backend/server/process_graph.py`; implementation and guide are together in each numbered directory under `knowledge_graph/stages/`. Stage 0 extracts PDF chunks; the backend embeds and saves them to PostgreSQL before the syllabus and graph stages run.

Supporting code is grouped by role inside the package: `stages/` contains ordered processing stages, `db/` contains PostgreSQL models and sessions, and `llm/` contains request handling and response schemas. Automated checks are in `tests/`.

For a PDF upload, the backend chunks the uploaded file and stores those chunks and embeddings in PostgreSQL. The graph stages retrieve only that PDF's chunks; the server returns a downloadable CSV and stores the graph in Neo4j. It creates a temporary uploaded-PDF copy, course outline, graph checkpoints, and LLM response caches inside `course-outline-*`; the server deletes that directory after the response. See `knowledge_graph/stages/stage_08_review_publish/README.md` for the complete output list and CSV columns.
