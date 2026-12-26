# Stage 1: Course outline

**Code:** `src/backend/server/index.js` receives and validates the PDF upload. Stage 0 chunks the PDF first; `src/backend/server/workers/process_graph.py` then calls this directory's `syllabus_extract.py`. `syllabus.py` parses the resulting course outline, and `syllabus_extract_prompts.py` holds the extraction prompts.

**Work:** The extractor follows the textbook table of contents for a textbook, or derives headings from lecture notes. It produces 6–10 numbered roots and an objective, then checks that the generated Markdown parses correctly.

**Output:** `course.md` in the upload's persistent `.graph_jobs/<fingerprint>/graph_work/` directory. Extraction response caches live under `llm_cache/syllabus_extract/` in that same directory so retries can reuse the completed outline.
