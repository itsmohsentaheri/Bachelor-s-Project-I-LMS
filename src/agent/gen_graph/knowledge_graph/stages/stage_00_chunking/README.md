# Stage 0: PDF chunking

**Code:** `chunk_pdf.py` extracts page text and splits it into overlapping, 500-token chunks. It returns chunk records in memory and has no database or embedding code.

**Backend handoff:** `src/backend/server/process_graph.py` embeds the chunks and saves them to `.chunk_store/<document_id>.csv` through `knowledge_graph/chunk_store.py`. Later graph stages retrieve only chunks from this uploaded PDF. Neo4j remains the graph store.

**Output:** chunk ID, page number, text, and token count for each non-empty PDF section. The backend adds the document ID and course name when storing each record.
