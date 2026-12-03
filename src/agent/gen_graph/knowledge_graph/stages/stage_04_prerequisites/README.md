# Stage 4: Local prerequisites

**Code:** This directory's `prereqs.py` and `prereq_prompts.py`.

**Work:** For each parent topic, the stage asks the LLM which child topics depend on other siblings. It expands relationships through nested branches to atomic leaves, then deduplicates the edges.

**Output:** `checkpoints/edges.json`, plus response cache files under `llm_cache/prereqs/`.
