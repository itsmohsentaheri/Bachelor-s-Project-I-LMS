# Stage 6: Cross-branch links

**Code:** This directory's `cross_branch.py` and `cross_branch_prompts.py`.

**Work:** The stage finds likely relationships between atoms in different syllabus branches using embedding similarity and shared source chunks. The LLM judges candidate directions; code filters weak or invalid links.

**Output:** `checkpoints/cross_edges.json`, plus response cache files under `llm_cache/cross_branch/`.
