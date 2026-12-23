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
  objective.

The final `source_coverage` status is one of `verified`, `semantically_verified`,
`unverified`, or `insufficient`:

* **`verified`** — deterministic provenance and relevance checks confirm sufficient
  coverage of the objective.
* **`semantically_verified`** — deterministic relevance was `unverified` (lexical /
  theoretical coverage below threshold) but no hard rejection applies, and a semantic
  verifier independently confirmed every required objective component against valid
  retrieved passages with verbatim supporting quotes. Deterministic provenance,
  relevance, and extraction-quality gates are never bypassed.
* **`unverified`** — relevant passages were accepted but evidence sufficiency could
  not be established.
* **`insufficient`** — coverage could not be established; the atom is retained but
  flagged for review.

The deterministic status, semantic status, and upgrade flag are preserved separately
in `atom["source_relevance"]` (`deterministic_status`, `semantic_status`,
`semantic_upgrade`) alongside component-level support results.

**Self-contained snapshots:** the complete chunk text (not an excerpt) is copied into
`atom["source_passages"]` with chunk ID, document ID, real page number, provenance,
source type, content hash, extraction metadata, and order. Runtime teaching, quiz and
citation code read these embedded passages and do not need the temporary CSV chunk
store.

**Output:** `checkpoints/atoms.json`, plus response cache files under `llm_cache/atom_meta/`.
