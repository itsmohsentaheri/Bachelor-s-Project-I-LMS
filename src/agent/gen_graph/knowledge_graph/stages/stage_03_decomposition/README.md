# Stage 3: Topic decomposition

**Code:** This directory's `decompose.py` and `decompose_prompts.py`.

**Work:** The stage reads the numbered roots from `course.md`, retrieves book chunks for each topic, and asks the LLM to recursively split topics into a hierarchical tree. The configured depth cap marks remaining leaves for review.

**Output:** `checkpoints/tree.json`. LLM response cache files are written beneath `llm_cache/decompose/`. Both are request-local during a web upload.
