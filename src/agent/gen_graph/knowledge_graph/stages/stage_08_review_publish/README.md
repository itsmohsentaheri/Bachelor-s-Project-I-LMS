# Stage 8: Publish and export

**Code:** This directory's `freeze.py`, `neo4j_store.py`, and `review.py`; orchestrated in `src/backend/server/process_graph.py`.

**Work:** The web flow deduplicates atoms, assigns stable node IDs, stores a versioned graph in Neo4j, then exports a CSV for download. It calls the freeze helpers directly; it does not run the separate human review workflow (`review.run`) or freeze CLI gate (`freeze.run`).

**Outputs for one successful PDF upload:**

- The uploaded bytes are copied to `upload.pdf` in a temporary `course-outline-*` folder.
- `graph_work/course.md`: extracted course objective and numbered roots.
- `graph_work/checkpoints/tree.json`: hierarchical topic tree.
- `graph_work/checkpoints/edges.json`: local prerequisite edges.
- `graph_work/checkpoints/atoms.json`: atomic topics with metadata and source chunk IDs.
- `graph_work/checkpoints/cross_edges.json`: cross-branch relationships.
- `graph_work/checkpoints/final_edges.json`: validated combined edge list.
- `graph_work/checkpoints/validation_report.json`: graph quality and coverage findings.
- `graph.csv`: temporary CSV with one row per atom. Its exact columns are `temp_id`, `title`, `root`, `parent_temp_id`, `depth`, `type`, `difficulty_weight`, `estimated_time_min`, `needs_review`, `in_degree`, `out_degree`, `isolated`, `prerequisites`, `dependents`, `learning_objective`, and `source_chunk_ids`. The server returns its bytes as a download named `<course-name>-graph.csv`.
- `graph_work/llm_cache/`: temporary cached syllabus, decomposition, metadata, prerequisite, and cross-branch model responses.
- Neo4j records: a versioned graph containing `GraphVersion`, `Topic`, and `Atom` nodes and `PREREQUISITE_OF` relationships.

All files and request-local LLM caches live under the temporary folder named `course-outline-*`; the Node server deletes it after sending the CSV or an error. PostgreSQL retains the uploaded PDF's chunks and embeddings, while the durable graph products are the downloadable CSV and the graph stored in Neo4j. The web path does not create the separate human-review artifacts `nodes.csv`, `graph.mmd`, `review_edits.json`, `reviewed_atoms.json`, `reviewed_edges.json`, or `freeze_report.json`.
