# Bachelor's Project I — LMS

An LLM-powered learning-management backend: turn a course PDF (textbook or lecture
notes) into a prerequisite **knowledge graph** of atomic learning units, grounded in
book chunks stored in a pgvector database.

## Layout

| Path | What it is |
| --- | --- |
| `src/bachelor_s_project_i_lms/` | The Python package — the graph-building pipeline |
| `teacher_agent_web/` | Teacher Agent web app: upload a course PDF, get the learning graph (CSV + Neo4j). See [its README](teacher_agent_web/README.md) |
| `src/bachelor_s_project_i_lms/scripts/chunk.ipynb` | Book ingestion notebook: chunk + embed a book PDF into the `book_chunks` table |

### The package

- `graph/` — the pipeline: syllabus extraction, topic decomposition, prerequisite
  edges, atom metadata, cross-chapter edges, validation, review, freeze. The frozen
  graph is published to Neo4j (`neo4j_store.py`).
- `db/` — PostgreSQL: the `book_chunks` vector store (`vector_search.py`), ORM
  session/models, the append-only event log, and `schema.sql` (the tutor runtime
  tables: items, learners, node_state, events).
- `llm/` — the OpenRouter client with Pydantic-validated outputs.
- `courses/` — course outline `.md` files (the pipeline's input contract).
- `tests/` — pytest suite (`pytest.ini` sets `pythonpath = src`).

## Storage

- **PostgreSQL + pgvector** — `book_chunks` (the retrieval source) and the tutor
  runtime tables.
- **Neo4j** — the generated knowledge graph: one frozen `(:GraphVersion)` per
  build, plus the full typed ontology described below.

### Knowledge-graph model

The graph is not a flat bag of atoms: it keeps the course hierarchy, typed
relationships, provenance and analytics.

| Nodes | Meaning |
| --- | --- |
| `(:Course)` | the course; owns one or more graph versions |
| `(:GraphVersion)` | one frozen build (course, kind, schema version, counts) |
| `(:Topic)` | a syllabus chapter, with order / atom count / time / difficulty |
| `(:Section)` | an intermediate heading between chapter and atom |
| `(:Atom)` | an atomic learning unit (objective, type, difficulty, time) |
| `(:Misconception)` | a common misconception attached to atoms |
| `(:SourceChunk)` | a `book_chunks` passage the atom is grounded in |

| Relationships | Meaning |
| --- | --- |
| `(:Course)-[:HAS_VERSION]->(:GraphVersion)` | version history |
| `(:Course)-[:HAS_TOPIC]->(:Topic)` | course chapters |
| `(:Topic)-[:HAS_SECTION]->(:Section)`, `(:Section)-[:HAS_SECTION]->(:Section)` | hierarchy |
| `(:Atom)-[:PART_OF]->(:Topic)/(:Section)`, `(:Atom)-[:IN_TOPIC]->(:Topic)` | membership |
| `(:Atom)-[:PREREQUISITE_OF {confidence, weight, rationale, origin}]->(:Atom)` | directed learning order |
| `(:Atom)-[:RELATED_TO {score, reason, symmetric}]->(:Atom)` | atoms grounded in the same passage |
| `(:Atom)-[:CONTRASTS_WITH {score, reason}]->(:Atom)` | confusable concepts in one chapter |
| `(:Atom)-[:HAS_MISCONCEPTION]->(:Misconception)` | misconceptions |
| `(:Atom)-[:GROUNDED_IN {page}]->(:SourceChunk)` | traceability into `book_chunks` |

Atoms also carry graph analytics (`in_degree`, `out_degree`, `learning_stage`,
`is_foundational`, `is_terminal`, `related_degree`, `chunk_count`), so a query
can find entry points, terminal outcomes and the learning order without
recomputing the DAG. The builder is `graph/knowledge_graph.py`; the store is
`graph/neo4j_store.py`.

## Setup

```bash
uv sync                                # Python dependencies
uv pip install sentence-transformers   # embedding stack used by the pipeline
pytest                                 # test suite
```

Set in the repo root `.env`: `DATABASE_URL` (the pgvector database the ingestion
notebook fills), `OPENROUTER_API_KEY` (LLM calls) and the `NEO4J_*` variables
(`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`).

### Run the pipeline

`graph/pipeline.py` is the control script: give it the addresses and it runs the
stages in order (`syllabus_extract -> decompose -> prereqs -> atom_meta ->
cross_branch -> validate -> review -> freeze`).

```bash
# full run from a PDF (extracts the course outline, then builds the graph)
python -m bachelor_s_project_i_lms.graph.pipeline \
  --pdf book.pdf --kind textbook --course "AI Engineering" \
  --dataset ai-engineering \
  --course-file src/bachelor_s_project_i_lms/courses/ai_engineering.md

# reuse an existing course file / checkpoints
python -m bachelor_s_project_i_lms.graph.pipeline \
  --course-file src/bachelor_s_project_i_lms/courses/computer_networks.md \
  --dataset computer-network --kind textbook --course "Computer Networks"

# a subset, and a gate-only dry run
python -m bachelor_s_project_i_lms.graph.pipeline --stages validate,review,freeze
python -m bachelor_s_project_i_lms.graph.pipeline --stages freeze --dry-run
```

Useful flags: `--workdir` (checkpoint directory), `--version` (Neo4j version,
default next free), `--force` (clear checkpoint JSONs, keep `llm_cache/`),
`--skip-db-check` (skip the `book_chunks` provenance check). After `uv sync` the
same command is available as `lms-pipeline`.

For the web app (upload a course PDF, download the graph CSV, graph stored in
Neo4j), see [teacher_agent_web/README.md](teacher_agent_web/README.md).
