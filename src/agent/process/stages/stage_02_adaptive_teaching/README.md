# Stage 2 — Adaptive teaching

This package turns a chapter's atoms into **Teaching Units** and writes one
depth-aware lesson per unit. It sits above the existing atom graph: atom
identities, prerequisites, and per-atom assessment are unchanged.

## Files

- `config.py` — central configuration, validation at import, depth thresholds,
  duration windows, lesson structures, and `load_config` / `validate_config` /
  `depth_for` / `lesson_spec`.
- `chapter_analyzer.py` — PageRank over real prerequisite edges, per-atom
  metrics (importance, complexity, prerequisite centrality, learner gap,
  learning value), `S_atom`, chapter aggregates, and depth classification.
- `grouping.py` — topological teaching order, cosine similarity over injected
  embeddings, greedy grouping with priority/duration constraints, validated LLM
  proposals, and a deterministic all-separate fallback.
- `planner.py` — `build_teaching_plan`, `validate_plan`, `plan_is_reusable`,
  `unit_by_id`, `unit_for_atom`. One optional LLM analysis call per chapter;
  every decision is code-owned.
- `teacher.py` — depth-aware unit prompt, structured lesson parsing/validation,
  Markdown recovery, and the targeted expansion prompt/parser.

## Data flow

1. The course stage collects chapter atoms, real prerequisite edges, learner
   evidence, and (optionally) embeddings.
2. `planner.build_teaching_plan` asks the model for metric estimates and group
   proposals, then validates and clamps them.
3. `chapter_analyzer` scores atoms; `grouping` forms units; `planner` assigns
   depth, duration, and `unit_<chapter:02d>_<order:02d>` ids.
4. The plan is persisted in `course.json` under `teaching_plans`.
5. `teacher.build_unit_prompt` writes the lesson prompt for one unit; the course
   stage calls the model and stores the validated lesson under `teaching_units`.

## Guarantees

- Every chapter atom appears in exactly one unit; ids are never changed.
- Prerequisite order is preserved inside and across units.
- A bad model response degrades to deterministic metrics, all-separate units, or
  a Markdown lesson recovery; it never drops an atom or blocks the learner.
- The package imports no database or provider modules, so it is testable
  offline with injected `complete_fn` and `embeddings`.
