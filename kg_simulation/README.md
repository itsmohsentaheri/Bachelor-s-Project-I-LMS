# Knowledge-Graph Construction Simulation (Neo4j)

This directory is the saved result of **simulating** the deterministic tail of the
knowledge-graph pipeline against the repository's **real checkpoint data**. Nothing
was executed from the project's pipeline entrypoints, and no live dependency was
touched:

- no PostgreSQL / pgvector connection
- no embedding model download (`sentence-transformers`)
- no LLM / OpenRouter calls
- no live Neo4j connection

The Neo4j publish step was reproduced with an **in-memory interpreter** of the exact
Cypher statements emitted by `neo4j_store.store_graph`, while the identity, dedupe and
row-building steps used the project's own pure functions
(`freeze.dedupe_atoms`, `freeze.build_node_rows`, `freeze.build_edge_rows`,
`freeze.dedupe_edges`, `freeze.check_gate`).

## Simulated steps

1. Load real `atoms.json` + `final_edges.json` (the Phase 6 output).
2. Run the Phase 1 gate (`check_gate`); provenance against `book_chunks` is skipped
   because the database is not available.
3. Assign stable `node_id = sha256(normalized objective + sorted source_ref)[:24]`.
4. Deduplicate atoms by `node_id` and rewire edges through the `temp_id -> node_id` map.
5. Deduplicate edges per `(from_id, to_id)` pair (highest confidence, manual first).
6. Build the full typed ontology with `knowledge_graph.build_knowledge_graph`:
   course/chapter/section/atom hierarchy, prerequisite DAG, `RELATED_TO` from
   shared provenance, `CONTRASTS_WITH` for confusable siblings, misconceptions
   and `SourceChunk` provenance, plus per-atom graph analytics.
7. Execute the real `neo4j_store.store_graph(..., kg=...)` transaction against the
   in-memory store: constraints/indexes -> `GraphVersion` (draft) -> `Topic` +
   `HAS_TOPIC` -> `Atom` + `IN_TOPIC` -> `PREREQUISITE_OF` -> edge-count check ->
   `Course`/`Section`/`Misconception`/`SourceChunk` + `PART_OF`/`RELATED_TO`/
   `CONTRASTS_WITH`/`GROUNDED_IN`/`HAS_MISCONCEPTION` -> status `frozen`.
8. Save the resulting graph state and a runnable Cypher reproduction.

## Results

| Course | Version | Atoms in -> stored | Prereq edges | Topics | Sections | Related | Contrasts | Gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pattern-lecture-2` | 1 | 6 -> 6 | 5 | 1 | 0 | 0 | 0 | 0 errors |
| `ai-engineering` | 2 | 123 -> 117 | 181 | 10 | 30 | 110 | 4 | 9 errors (duplicate ids), 1 warning |
| `computer-network` | 3 | 137 -> 137 | 220 | 8 | 20 | 46 | 1 | 0 errors |

Final simulated database: **3 courses, 3 graph versions, 19 topics, 50 sections,
260 atoms, 406 prerequisite edges, 156 related edges, 5 contrast edges, 846
misconceptions and 510 source chunks**, all versions `frozen`. Invariants
verified: no dangling edges, no self-loops, no parallel edges, every atom linked
`IN_TOPIC`/`PART_OF` to an existing `Topic`/`Section`, and every `GROUNDED_IN`
target exists.

### Findings

- `ai-engineering` has 6 atoms sharing a `node_id` and 3 duplicate `temp_id`s. The
  web-publish path (`dedupe_atoms`) drops the 6 duplicate atoms and rewires edges,
  which is why 123 -> 117 atoms and 185 -> 181 edges. The CLI freeze gate would reject
  this input until the duplicates are merged in review.
- `ai-engineering` still has 3 `needs_review` atoms (warning only).
- `pattern-lecture-2` and `computer-network` pass the structural gate cleanly.
- The committed `pattern-lecture-2/checkpoints/freeze_report.json` shows provenance
  errors (`source_ref not in book_chunks`) from a real dry run; that check needs the
  pgvector database, so it is intentionally skipped here.

## Files

Per course (`pattern-lecture-2/`, `ai-engineering/`, `computer-network/`):

- `report.json` — gate results, counts, published summary, simulated store stats.
- `version_state_v<N>.json` — nodes/relationships **for that graph version only**.
- `graph_state.json` — full simulated database snapshot after that publish
  (cumulative across the shared store).
- `neo4j_load.cypher` — literal Cypher that reproduces the publish in Neo4j Browser.

- `summary.json` — one-row-per-dataset overview.
- `simulate_kg.py` — reference implementation of the simulation (not required to
  read the results).

## Loading into a real Neo4j later

Once Neo4j is reachable, paste a course's `neo4j_load.cypher` into Neo4j Browser, or
run the real pipeline (`freeze.run` / `process_graph.py`) now that its prerequisites
are installed. The Cypher emits the same constraints and `MERGE` semantics used by
`neo4j_store.py`.
