# Agent: learner process

The learner package is `process/`. It teaches from the uploaded document and published graph, while the backend owns HTTP requests and persists chat/document state.

## Flow

1. **Choose a starting point.** Linear courses can begin with the opening quiz. Knowledge-graph courses use adaptive onboarding to collect learner goals, prior knowledge, needs, time, and focus.
2. **Build the plan.** `stages/stage_00_onboarding/onboarding.py` turns the profile into a chapter plan, prunes irrelevant atoms, and restores prerequisites for every selected atom. The plan is an induced subgraph: `plan.edges` keeps only prerequisite links whose two endpoints are both selected. Excluded atoms include a reason; with no useful profile, the full course remains available.
3. **Plan a chapter.** `stages/stage_02_adaptive_teaching/` scores atoms, groups related atoms into teaching units, and selects brief, standard, or deep teaching depth. Plans are stored with course state and tied to graph/profile revisions.
4. **Teach from the book.** The course coordinator in `stages/stage_02_adaptive_teaching/course.py` retrieves source passages and requests a structured lesson. A unit may contain related atoms, but each atom is assessed separately.
5. **Assess and progress.** `stages/stage_03_assessment/book_questions.py` prefers questions already present in the book. Atom tests, chapter quizzes, and the final quiz use book-grounded material; passing thresholds and progression are enforced by course state.
6. **Persist learner state.** The backend stores course state and reports under `.agent_chats/<chat_id>/documents/<document_id>/` and exposes only scoped actions to the frontend.

## Main modules

- `stages/stage_01_placement/quiz.py`: opening and final quiz generation/scoring.
- `stages/stage_02_adaptive_teaching/course.py`: roadmap actions, lessons, unit/atom tests, chapter quizzes, expansion, and progression.
- `stages/stage_02_adaptive_teaching/chapter_analyzer.py`: atom-level chapter signals and learner gaps.
- `grouping.py`: unit grouping; `planner.py`: plan creation and checks; `teacher.py`: structured lesson generation and validation; `config.py`: adaptive teaching settings.
- `stages/stage_00_onboarding/onboarding.py`: interview and personalized plan construction.
- `stages/stage_03_assessment/book_questions.py`: extraction and selection of book questions.

Adaptive teaching is enabled by default. Set `ADAPTIVE_TEACHING_ENABLED=0` to use the original one-atom lesson flow. Tests for this package are under `process/tests/`.
