# Learner assessment process

This process assesses a learner against the complete text stored for one uploaded document.

## Stages

- `stages/stage_01_quiz.py` creates a document-wide multiple-choice quiz, accepts the learner's selections after they finish, scores the result, and writes `.agent_chats/<chat>/documents/<document>/quiz.md`.

The active quiz file temporarily holds its answer key on the server. It is deleted after assessment. The downloadable `quiz.md` contains the score, strengths, learning gaps, and recommendations; it does not contain question-by-question selections or the answer key.
