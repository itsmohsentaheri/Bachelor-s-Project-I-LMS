# Stage 8: Publish and export

**Code:** This directory's `freeze.py`, `neo4j_store.py`, and `review.py`; orchestrated in `src/backend/server/workers/process_graph.py`.

**Work:** The web flow deduplicates atoms, assigns stable node IDs, stores a versioned graph in Neo4j, then exports a CSV for download. It calls the freeze helpers directly; it does not run the separate human review workflow (`review.run`) or freeze CLI gate (`freeze.run`).

**Outputs for one successful knowledge-graph upload:**

- The uploaded bytes are kept as `upload.pdf` in `.graph_jobs/<fingerprint>/` so a matching retry can resume.
- `graph_work/course.md`: extracted course objective and numbered roots.
- `graph_work/checkpoints/tree.json`: hierarchical topic tree.
- `graph_work/checkpoints/edges.json`: local prerequisite edges.
- `graph_work/checkpoints/atoms.json`: atomic topics with metadata and source chunk IDs.
- `graph_work/checkpoints/cross_edges.json`: cross-branch relationships.
- `graph_work/checkpoints/final_edges.json`: validated combined edge list.
- `graph_work/checkpoints/validation_report.json`: graph quality and coverage findings.
- When the upload chooses the linear output instead, Stage 9 writes
  `graph_work/reading_path.json` and `reading_path.csv` at the job root (see
  `stage_09_linear_traversal/`). The shared `graph_work/` directory is reused.
- `graph.csv`: temporary CSV with one row per atom. Its exact columns are `temp_id`, `title`, `root`, `parent_temp_id`, `depth`, `type`, `difficulty_weight`, `estimated_time_min`, `needs_review`, `in_degree`, `out_degree`, `isolated`, `prerequisites`, `dependents`, `learning_objective`, and `source_chunk_ids`. The server returns its bytes as a download named `<course-name>-graph.csv`.
- `graph_work/llm_cache/`: cached syllabus, decomposition, metadata, prerequisite, and cross-branch model responses.
- Neo4j records: a versioned graph containing `GraphVersion`, `Topic`, and `Atom` nodes. Knowledge-graph uploads publish the linear graph first: atoms are stored with no `PREREQUISITE_OF` edges, and the validated prerequisite candidates are stored as `CANDIDATE_PREREQUISITE_OF` relationships. Onboarding later selects the goal-relevant induced subgraph from those candidates. `Topic` and `Atom` nodes carry a `toc_order` property so the linear reading path can be rebuilt from Neo4j.

The upload and its resumable checkpoints live under `.graph_jobs/<fingerprint>/`. The fingerprint includes the PDF's SHA-256 hash, filename, size, browser modification time and type, course name, and document kind. The CSV chunk store (`.chunk_store/<document_id>.csv`) retains the uploaded PDF's chunks and embeddings; Neo4j stores the graph. The web path does not create the separate human-review artifacts `nodes.csv`, `graph.mmd`, `review_edits.json`, `reviewed_atoms.json`, `reviewed_edges.json`, or `freeze_report.json`.
