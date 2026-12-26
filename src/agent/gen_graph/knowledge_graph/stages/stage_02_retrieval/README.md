# Stage 2: Embeddings and PDF retrieval

**Code:** This directory's `vector_search.py` and the shared `knowledge_graph/sources/chunk_store.py`; orchestration is in `src/backend/server/workers/process_graph.py`.

**Work:** The backend has already stored this upload's chunks and their embeddings in a per-document CSV file (`.chunk_store/<document_id>.csv`). During decomposition and metadata enrichment, this stage embeds each topic query and retrieves only matching chunks from the current PDF with an in-process cosine search. Those chunks ground generated content and provide provenance.

**Embedding providers:** `EMBEDDING_SOURCE` selects `local` (sentence-transformers model at `EMBEDDING_MODEL_NAME`, default `models/bge-large-en-v1.5`), `gapgpt`, or `cloudflare`. All paths normalize to 1,024 dimensions. The local model is loaded once per process; set `EMBEDDING_DEVICE` to force `cpu`/`cuda` and `EMBEDDING_BATCH_SIZE` to tune throughput.

**Output:** Retrieved chunk IDs, page numbers, and text are passed to later stages in memory. No per-upload retrieval file is written. The CSV chunk store retains the source chunks; Neo4j stores the generated graph.
