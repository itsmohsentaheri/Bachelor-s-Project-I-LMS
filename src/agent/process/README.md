# Learner assessment process

This process assesses a learner against the complete text stored for one uploaded document.

## Stages

- `stages/stage_01_quiz.py` creates a document-wide multiple-choice quiz, accepts the learner's selections after they finish, scores the result, and writes `.agent_chats/<chat>/documents/<document>/quiz.md`.
- `stages/stage_02_03_course.py` follows the published atom order. For each atom, a teaching agent writes a source-grounded explanation, then an assessment agent creates three questions. An atom becomes complete after a score of at least 80%; learners can rework or retest it. Progress and active tests live in `.agent_chats/<chat>/documents/<document>/course.json`.
- `stages/book_questions.py` extracts questions the book already asks (numbered exercises, review questions, question sentences). Atom tests and chapter quizzes use those first; only when the book has no usable question does the assessment agent write one from the book's own text.

## Linear courses

When the upload is processed in **linear** mode, the course walks the book chapter by chapter:

1. Teach every atom in the current chapter.
2. After each lesson, give the atom test (book question first, generated from the book text only if needed).
3. Once every atom in the chapter is complete, give a multi-question chapter quiz.
4. Passing the chapter quiz (80%) unlocks the next chapter.

The opening quiz is skipped in linear mode; the final quiz remains available after every chapter quiz is passed. Chapter state lives under `chapters` in `course.json`, and the backend exposes `chapter_quiz` / `chapter_submit` alongside the atom actions.

Knowledge-graph documents keep the original flow: opening quiz, atom tests, then the final quiz.

The active quiz file temporarily holds its answer key on the server. It is deleted after assessment. The downloadable `quiz.md` contains the score, strengths, learning gaps, and recommendations; it does not contain question-by-question selections or the answer key.
