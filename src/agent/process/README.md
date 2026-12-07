# Learner assessment process

This process assesses a learner against the complete text stored for one uploaded document.

## Stages

- `stages/stage_01_quiz.py` creates a document-wide multiple-choice quiz, accepts the learner's selections after they finish, scores the result, and writes `.agent_chats/<chat>/documents/<document>/quiz.md`.
- `stages/stage_02_03_course.py` follows the published atom order. For each atom, a teaching agent writes a source-grounded explanation, then an assessment agent creates three questions. An atom becomes complete after a score of at least 80%; learners can rework or retest it. Progress and active tests live in `.agent_chats/<chat>/documents/<document>/course.json`.
- After all atoms are complete, the document-wide quiz agent runs again and writes `final-quiz.md`. The opening and final reports are separate; comparison is not implemented yet.

The active quiz file temporarily holds its answer key on the server. It is deleted after assessment. The downloadable `quiz.md` contains the score, strengths, learning gaps, and recommendations; it does not contain question-by-question selections or the answer key.
