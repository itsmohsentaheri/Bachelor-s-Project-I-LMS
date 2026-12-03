# Stage 5: Atom metadata

**Code:** This directory's `atom_meta.py` and `atom_meta_prompts.py`.

**Work:** Each atomic topic is matched to book chunks. The LLM proposes a learning objective, time estimate, difficulty, type, and misconceptions. Code checks every cited chunk ID against the retrieved rows; ungrounded atoms are marked for review.

**Output:** `checkpoints/atoms.json`, plus response cache files under `llm_cache/atom_meta/`.
