# Agent: knowledge-graph generation

The graph package is `gen_graph/knowledge_graph/`. The backend invokes it through `src/backend/server/workers/process_graph.py`; this document describes the Python domain pipeline and its data contracts.

## Stage sequence

| Stage | Package | Responsibility |
| --- | --- | --- |
| 0 | `stages/stage_00_chunking/` | Extract page-aware text chunks from the source PDF. The backend embeds and stores these in the CSV chunk store. |
| 1 | `stages/stage_01_syllabus/` | Parse or infer a course outline and learning objective. |
| 2 | `stages/stage_02_retrieval/` | Retrieve document-specific evidence for graph-generation prompts. |
| 3 | `stages/stage_03_decomposition/` | Decompose outline chapters into a topic tree and atomic learning topics. |
| 4 | `stages/stage_04_prerequisites/` | Identify prerequisite relationships between learning atoms. |
| 5 | `stages/stage_05_metadata/` | Add objectives, evidence references, and atom metadata. |
| 6 | `stages/stage_06_cross_branch/` | Find useful prerequisite links across separate branches. |
| 7 | `stages/stage_07_validation/` | Check graph integrity, coverage, cycles, and redundant edges. |
| 8 | `stages/stage_08_review_publish/` | Review edits, assign stable identities, gate, persist a version to Neo4j, and export graph CSV. |
| 9 | `stages/stage_09_linear_traversal/` | Build a reading path in source table-of-contents order and publish the linear course. |

Stages 0–5 are shared. Knowledge-graph mode runs 6–8; linear mode runs 9. Each stage directory contains its implementation, prompt files where applicable, and a stage README.

## Shared infrastructure and state

- `paths.py` defines the dataset and checkpoint locations. `LMS_DATASET` selects the dataset under `src/data/graph_runs/`; `COURSE_FILE` currently points at `src/data/courses/ai_engineering.md`.
- `chunk_store.py` persists source chunks and embeddings as CSV and supports document-scoped retrieval/cache operations.
- `llm/client.py` centralizes configured model calls, schema validation, and usage/event logging; `llm/schemas.py` contains structured request/response models.
- `db/` contains SQLAlchemy session/model support, event persistence, and the SQL schema. Neo4j graph operations are in Stage 8's `neo4j_store.py`.

Pipeline checkpoint files are reproducible working state. The web upload path isolates work by fingerprint under `.graph_jobs/`; standalone graph runs use the configured `src/data/graph_runs/<dataset>/checkpoints/` path. Keep generated checkpoints out of source changes.

## Graph contract

The published model contains course topics/atoms with stable IDs, chapter/root association, learning objectives, and references to source chunk IDs. Prerequisite edges point from prerequisite to dependent topic. Validation and publication reject malformed endpoints and cycles; graph versioning is handled by the Neo4j store. Linear courses preserve source ordering and are marked with linear mode metadata instead of prerequisite edges.

Use the stage-specific READMEs for artifact names, command examples, and CSV columns. Use [`PROCESS.MD`](PROCESS.MD) for how this graph is consumed by tutoring and [`TOOLS.MD`](TOOLS.MD) for model-access contracts.
