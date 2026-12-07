# Stage 9: Linear reading path

This stage is the alternative output to the prerequisite knowledge graph. The
user chooses one of two modes when uploading a PDF:

- **Knowledge graph** (Stages 6-8): find prerequisites, validate the graph, and
  publish `PREREQUISITE_OF` edges to Neo4j for request-driven traversal.
- **Linear reading path** (this stage): walk the same topics and atoms in the
  book's table-of-contents order, as if reading the textbook front to back.

Both modes share Stages 0-5 (chunking, outline extraction, decomposition, and
atom metadata). Stage 9 only runs for the linear mode and needs no prerequisite,
cross-branch, or validation work.

After building the reading path, the web pipeline also publishes the linear
atoms to Neo4j with `mode = "linear"` and no `PREREQUISITE_OF` edges. The tutor
needs that atom list (and its chapter/`parent_topic`) to teach and test the
course chapter by chapter.

## How the order is defined

The order is already captured by the generation pipeline:

1. `course.md` lists the root chapters in order.
2. `tree.json` stores each chapter as a pre-order topic tree in document order.
3. `atoms.json` lists the atomic leaves in the same document order.

**Code:** This directory's `linear.py`.

**Work:** `linear.py` performs a depth-first pre-order walk of `tree.json`, yielding every
heading and atom with a 1-based `position`, its chapter (`root`), depth, parent
title, and, for atoms, the stable Neo4j `node_id`.

**Output:** `graph_work/reading_path.json` inside the shared work directory and
`reading_path.csv` at the job root. The server returns the CSV as the download
named `<course>-reading-path.csv`.

## Usage

```bash
python -m knowledge_graph.stages.stage_09_linear_traversal.linear \
  --tree  src/data/graph_runs/ai-engineering/checkpoints/tree.json \
  --atoms src/data/graph_runs/ai-engineering/checkpoints/atoms.json \
  --json  reading_path.json --csv reading_path.csv
```

Read a published graph back from Neo4j (requires the `toc_order` property that
`neo4j_store.store_graph` writes):

```bash
python -m knowledge_graph.stages.stage_09_linear_traversal.linear --neo4j-version 3 --csv reading_path.csv
```

The web upload flow writes these files when the user selects the linear output.
It reuses the same `graph_work/` directory as the knowledge-graph mode, so
switching modes for one PDF does not repeat Stages 0-5.

## API

- `build_reading_path(tree, atoms)` returns `ReadingStep` objects.
- `steps_from_tree(tree, atoms)` / `steps_from_atoms(atoms)` build from one source.
- `run(...)` loads checkpoints and writes JSON/CSV.
- `run_from_neo4j(session, version)` rebuilds the path from a published graph.
