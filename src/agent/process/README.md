# Learner assessment process

This process assesses a learner against the complete text stored for one uploaded document.

## Stages

- `stages/stage_00_onboarding/onboarding.py` interviews knowledge-graph learners and builds their personalized prerequisite-aware chapter plan.
- `stages/stage_01_placement/quiz.py` creates a document-wide multiple-choice quiz, accepts the learner's selections after they finish, scores the result, and writes `.agent_chats/<chat>/documents/<document>/quiz.md`.
- `stages/stage_02_adaptive_teaching/course.py` follows the published atom order. With adaptive teaching enabled it plans **Teaching Units** (one or more related atoms) and writes one depth-aware lesson per unit. Atom questions are optional practice; a unit test covering its atoms requires at least 70% to unlock the next unit. Progress, plans, and active tests live in `.agent_chats/<chat>/documents/<document>/course.json`.
- `stages/stage_02_adaptive_teaching/` scores atoms, groups them into units, chooses brief/standard/deep depth, validates plans, and builds/validates the unit lesson. See its `README.md` for the data flow and guarantees.
- `stages/stage_03_assessment/book_questions.py` extracts questions the book already asks (numbered exercises, review questions, question sentences). Atom tests and chapter quizzes use those first; only when the book has no usable question does the assessment agent write one from the book's own text.

The stage package exposes `onboarding` and `book_questions` for existing callers. Source tests under `tests/` stay version-controlled; only their generated cache and coverage output are ignored.

## Adaptive teaching

Adaptive teaching is on by default for both linear and knowledge-graph courses
and can be disabled with `ADAPTIVE_TEACHING_ENABLED=0`, which restores the
original one-atom lesson path exactly.

- **Planning:** the planner scores each atom (importance, complexity,
  prerequisite centrality, learner gap, learning value), groups related atoms
  into units, and picks a depth and duration. Plans are versioned by graph
  version and learner-profile revision.
- **Teaching:** `teach_unit` retrieves sources for every atom in the unit and
  asks for a structured, source-grounded lesson; invalid output gets one concise
  repair attempt, then recovers as rendered Markdown instead of showing a false
  plain-text warning or blocking the learner.
- **Assessment:** atom tests are practice. Each unit has an assessment covering
  its atoms, with a question count based on the source and topic details. A score
  of at least 70% completes the unit; chapter and final quizzes are unchanged.
- **Adaptation:** `expand_atom` gives extra help only to atoms below the pass
  threshold (or marked `needs_review`), leaving other atoms' progress intact.

## Linear courses

When the upload is processed in **linear** mode, the course walks the book chapter by chapter:

1. Teach every atom in the current chapter.
2. Offer optional atom practice, then assess each unit (book questions first, generated from the book text only if needed).
3. Once every unit in the chapter is complete, give a multi-question chapter quiz.
4. Passing the chapter quiz (80%) unlocks the next chapter.

Neither chapter flow uses the opening quiz; the final quiz remains available after every chapter quiz is passed. Chapter state lives under `chapters` in `course.json`, and the backend exposes `chapter_quiz` / `chapter_submit` alongside the atom actions.

## Knowledge-graph courses

Knowledge-graph uploads build the linear graph first (atoms in table-of-contents order, no drawn edges) and keep prerequisite candidates aside. The web UI starts the adaptive onboarding interview automatically as soon as that linear graph is ready:

1. `onboarding_start` asks the first goal question, grounded in the PDF outline and source excerpts.
2. `onboarding_reply` continues the conversation one question at a time, naming real chapters/topics from the PDF, until the agent understands the learner's exact goal and scope (goals, needs, prior knowledge, time, focus topics). It stops as soon as that is clear. Partial profiles are merged across turns, and if the interview ends without a usable profile (for example at the turn cap), `onboarding.summarize` re-reads the whole conversation to extract it before the plan is built. JSON replies retry with a larger token budget when a reasoning model returns no text.
3. When the profile is ready, `onboarding.build_plan` prunes the published atoms against the learner's goals and needs, keeps the prerequisites of every selected atom, and orders the survivors into a personalized knowledge tree (chapters/phases). Skipped atoms are recorded with a reason in `plan.skipped`. The plan is an induced subgraph of the prerequisite candidates (`candidate_prerequisites`, falling back to `prerequisites`): `plan.edges` contains only links whose two endpoints are both selected, and the roadmap and graph view draw only those edges.
4. Teaching then uses the same chapter flow as linear mode: unit lesson and optional atom practice → unit test → chapter quiz → next chapter.

For an unlocked knowledge-graph chapter, a three-question chapter placement test is available only if the learner explicitly said in onboarding that they know the whole original chapter; a personalized chapter spanning multiple original chapters requires a claim for each. Individual topic checks are offered only for topics the learner explicitly said they know. Claims are extracted from onboarding with learner-message evidence; uncertain claims do not enable placement. Passing the chapter test at 80% completes the chapter; after failure, individually claimed topics can be checked, and other topics remain for study. A correct topic answer completes that atom, while an incorrect answer requires the learner to study it and pass its regular test before continuing. Existing onboarding conversations are checked when the roadmap is loaded without restarting the interview.

`onboarding_build` can rebuild the plan from an existing profile. Atoms excluded by the personalized plan cannot be taught, and the roadmap reports how many were skipped for the learner's goals. When no goals were captured, the full course is used. The final quiz unlocks after every plan chapter quiz is passed.

The active quiz file temporarily holds its answer key on the server. It is deleted after assessment. The downloadable `quiz.md` contains the score, strengths, learning gaps, and recommendations; it does not contain question-by-question selections or the answer key.
