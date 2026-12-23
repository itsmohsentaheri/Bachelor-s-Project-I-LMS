# Stage 5: Atom metadata

**Code:** This directory's `atom_meta.py`, `atom_meta_prompts.py`, and `source_retrieval.py`.

**Work:** Each atomic topic is matched to book chunks using its full context (title,
decomposition summary, learning objective, concept terms, formulas). Retrieval is
hybrid: semantic similarity plus lexical overlap, inherited decomposition context
chunks, and neighbouring-chunk expansion. The LLM proposes a learning objective, time
estimate, difficulty, type, misconceptions, and supporting chunk IDs.

Code then performs two independent checks:

* **Provenance** — every cited chunk ID must be among the retrieved chunks.
* **Relevance** — `knowledge_graph/atom_sources.py` verifies that the selected
  passages actually support the atom's concept and objective. TOC entries are never
  evidence; exercise-only passages cannot be the sole evidence for a theoretical
  objective. Atoms whose coverage cannot be established are retained but marked
  `source_coverage = insufficient/unverified`.

**Self-contained snapshots:** the complete chunk text (not an excerpt) is copied into
`atom["source_passages"]` with chunk ID, document ID, real page number, provenance,
source type, content hash, extraction metadata, and order. Runtime teaching, quiz and
citation code read these embedded passages and do not need the temporary CSV chunk
store.

**Output:** `checkpoints/atoms.json`, plus response cache files under `llm_cache/atom_meta/`.
