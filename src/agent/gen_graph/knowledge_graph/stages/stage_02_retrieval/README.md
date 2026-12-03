# Stage 2: Embeddings and PDF retrieval

**Code:** This directory's `vector_search.py`, plus the shared `knowledge_graph/db/session.py` and `knowledge_graph/db/models.py`; orchestration is in `src/backend/server/process_graph.py`.

**Work:** The backend has already stored this upload's chunks and their embeddings in PostgreSQL/pgvector. During decomposition and metadata enrichment, this stage embeds each topic query and retrieves only matching chunks from the current PDF. Those chunks ground generated content and provide provenance.

**Output:** Retrieved chunk IDs, page numbers, and text are passed to later stages in memory. No per-upload retrieval file is written. PostgreSQL retains the source chunks; Neo4j stores the generated graph.
