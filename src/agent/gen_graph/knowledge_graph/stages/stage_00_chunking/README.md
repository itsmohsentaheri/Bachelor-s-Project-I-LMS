# Stage 0: PDF chunking

**Code:** `chunk_pdf.py` extracts page text and splits it into overlapping, 500-token chunks. It returns chunk records in memory and has no database or embedding code.

**Backend handoff:** `src/backend/server/workers/process_graph.py` embeds the chunks and saves them to `.chunk_store/<document_id>.csv` through `knowledge_graph/sources/chunk_store.py`. Later graph stages retrieve only chunks from this uploaded PDF. Neo4j remains the graph store.

**Output:** chunk ID, page number, text, and token count for each non-empty PDF section. The backend adds the document ID and course name when storing each record.

**Chunk-store lifecycle:** the CSV store is a temporary working store. After a graph
is published, every atom carries a complete source snapshot (`source_passages`), so
runtime teaching no longer needs the CSV. Cleanup is opt-in via
`CHUNK_STORE_RETENTION` (`keep` by default, `archive`, or `purge`) and is handled by
`knowledge_graph/chunk_lifecycle.py`. It refuses to run unless the graph was persisted,
every referenced chunk is embedded with a valid content hash, and no other graph
version still references the chunks. `archive` keeps a durable copy that reads fall
back to, so regeneration remains possible; `purge` requires an existing archive.
