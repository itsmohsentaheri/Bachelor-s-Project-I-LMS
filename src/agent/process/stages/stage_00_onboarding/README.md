# Stage 0: learner onboarding

`onboarding.py` conducts the knowledge-graph learner interview and turns the resulting goals and needs into a prerequisite-aware chapter plan. The course stage calls it before teaching starts; linear courses skip onboarding.

## Interview

- `start(graph, complete_fn, excerpts=...)` asks the first goal question. It receives the PDF outline (chapters, topics, learning objectives) and source excerpts so the question is grounded in the actual document. The fallback question names the PDF's chapters.
- `reply(graph, messages, complete_fn, excerpts=...)` asks varied questions and finishes when the goal and scope are clear, the learner asks to stop, or four answers have been given. Learners can also finish early using the course interface. `merge_profiles` accumulates partial profiles across turns and `has_signal` reports whether the planner has anything to filter on; without a usable profile the full course is retained.
- `summarize(graph, messages, complete_fn, excerpts=...)` re-reads the whole interview to extract the learner profile. The course stage calls it when the interview ends without a usable profile (for example at `MAX_TURNS`), so the plan still follows the learner's stated goal instead of the full course.
- `build_plan(graph, profile, complete_fn)` selects the atoms that serve the learner's goals, re-inserts their transitive prerequisites, and returns the induced subgraph. It reads `candidate_prerequisites` when present (knowledge-graph uploads publish the linear graph first and keep candidates aside) and falls back to `prerequisites` for plain graphs.

JSON-producing calls go through `_complete_json`, which retries with a larger token budget when a reasoning model spends its budget on hidden thinking and returns empty or truncated content.
