# Stage 1: Course outline

**Code:** `src/backend/server/index.js` receives and validates the PDF upload. Stage 0 chunks the PDF first; `src/backend/server/process_graph.py` then calls this directory's `syllabus_extract.py`. `syllabus.py` parses the resulting course outline, and `syllabus_extract_prompts.py` holds the extraction prompts.

**Work:** The extractor follows the textbook table of contents for a textbook, or derives headings from lecture notes. It produces 6–10 numbered roots and an objective, then checks that the generated Markdown parses correctly.

**Output:** `course.md` in the request's temporary work directory. Extraction response caches live under `llm_cache/syllabus_extract/` in that same work directory. The whole directory is removed after the HTTP response.
