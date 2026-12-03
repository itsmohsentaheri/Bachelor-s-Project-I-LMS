# Stage 7: Validation

**Code:** This directory's `validate.py`; it reads the checkpoints produced by stages 3–6.

**Work:** The validator combines local and cross-branch edges, checks tree coverage, duplicate atoms, graph structure, cycles, and long chains, then removes invalid or redundant edges. Embedding checks are enabled by the web processor.

**Output:** `checkpoints/final_edges.json` and `checkpoints/validation_report.json`.
