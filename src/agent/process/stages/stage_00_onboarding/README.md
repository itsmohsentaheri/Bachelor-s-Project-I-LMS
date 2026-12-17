# Stage 0: learner onboarding

`onboarding.py` conducts the knowledge-graph learner interview and turns the resulting goals and needs into a prerequisite-aware chapter plan. The course stage calls it before teaching starts; linear courses skip onboarding.

## Interview

- `start(graph, complete_fn, excerpts=...)` asks the first goal question. It receives the PDF outline (chapters, topics, learning objectives) and source excerpts so the question is grounded in the actual document. The fallback question names the PDF's chapters.
- `reply(graph, messages, complete_fn, excerpts=...)` continues one question at a time, keeps every question grounded in the PDF, and sets `done` as soon as the exact goal and scope are clear (or when the learner asks to stop).
- `build_plan(graph, profile, complete_fn)` selects the atoms that serve the learner's goals, re-inserts their transitive prerequisites, and returns the induced subgraph. It reads `candidate_prerequisites` when present (knowledge-graph uploads publish the linear graph first and keep candidates aside) and falls back to `prerequisites` for plain graphs.
