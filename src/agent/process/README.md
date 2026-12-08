# Learner assessment process

This process assesses a learner against the complete text stored for one uploaded document.

## Stages

- `stages/stage_00_onboarding/onboarding.py` interviews knowledge-graph learners and builds their personalized prerequisite-aware chapter plan.
- `stages/stage_01_quiz.py` creates a document-wide multiple-choice quiz, accepts the learner's selections after they finish, scores the result, and writes `.agent_chats/<chat>/documents/<document>/quiz.md`.
- `stages/stage_02_03_course.py` follows the published atom order. For each atom, a teaching agent writes a source-grounded explanation, then an assessment agent creates three questions. An atom becomes complete after a score of at least 80%; learners can rework or retest it. Progress and active tests live in `.agent_chats/<chat>/documents/<document>/course.json`.
- `stages/stage_03_assessment/book_questions.py` extracts questions the book already asks (numbered exercises, review questions, question sentences). Atom tests and chapter quizzes use those first; only when the book has no usable question does the assessment agent write one from the book's own text.

The stage package exposes `onboarding` and `book_questions` for existing callers. Source tests under `tests/` stay version-controlled; only their generated cache and coverage output are ignored.

## Linear courses

When the upload is processed in **linear** mode, the course walks the book chapter by chapter:

1. Teach every atom in the current chapter.
2. After each lesson, give the atom test (book question first, generated from the book text only if needed).
3. Once every atom in the chapter is complete, give a multi-question chapter quiz.
4. Passing the chapter quiz (80%) unlocks the next chapter.

Neither chapter flow uses the opening quiz; the final quiz remains available after every chapter quiz is passed. Chapter state lives under `chapters` in `course.json`, and the backend exposes `chapter_quiz` / `chapter_submit` alongside the atom actions.

## Knowledge-graph courses

Knowledge-graph uploads start with an adaptive onboarding interview instead of an opening quiz:

1. `onboarding_start` asks the first question.
2. `onboarding_reply` continues the conversation one question at a time until the agent has the learner's goals, needs, prior knowledge, time, and focus topics.
3. When the profile is ready, `onboarding.build_plan` prunes the published atoms against the learner's goals and needs, keeps the prerequisites of every selected atom, and orders the survivors into a personalized knowledge tree (chapters/phases). Skipped atoms are recorded with a reason in `plan.skipped`.
4. Teaching then uses the same chapter flow as linear mode: atom lesson → atom test → chapter quiz → next chapter.

`onboarding_build` can rebuild the plan from an existing profile. Atoms excluded by the personalized plan cannot be taught, and the roadmap reports how many were skipped for the learner's goals. When no goals were captured, the full course is used. The final quiz unlocks after every plan chapter quiz is passed.

The active quiz file temporarily holds its answer key on the server. It is deleted after assessment. The downloadable `quiz.md` contains the score, strengths, learning gaps, and recommendations; it does not contain question-by-question selections or the answer key.
