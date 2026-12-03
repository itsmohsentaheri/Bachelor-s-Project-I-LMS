# Project file inventory

Updated snapshot after the source/data directory reorganization. It lists every file currently present outside .git/ and does not print secrets from .env.

Current working-tree snapshot: 112 files outside .git/. Cache deletions and file moves are pending Git changes; relocated paths appear as old-path deletions and new files until Git stages the moves.

.git/ is excluded because it contains Git internals, not project source files.

## New layout

- src/frontend/: website browser files (HTML, CSS, and browser JavaScript).
- src/backend/server/: Node HTTP server and its Python status/processing scripts, package metadata, and setup docs.
- src/agent/gen_graph/knowledge_graph/: Python graph-generation package, scripts, and tests, preserving its internal package layout.
- src/agent/gen_graph/simulate_kg.py: offline graph-publishing simulator.
- src/data/prompts/: prompt-template Python modules, moved here as requested.
- src/data/courses/: sample course outlines.
- src/data/graph_runs/: saved graph checkpoints and review artifacts by dataset.
- src/data/neo4j_simulation/: saved simulation reports, states, and Cypher scripts.
- Root project configuration/docs remain outside src because Python, uv, pytest, Git, and Python version managers discover these files at the repository root. They are not application data and do not belong in src/data/important_data.
- No .ini, .toml, or .lock files were removed or moved: pytest.ini, pyproject.toml, and uv.lock are active project configuration. pytest.ini now points to the relocated package and tests.
- .python-version and .gitignore are active root-level tooling files. .env contains local environment settings and credentials, so it stays at root and its values are omitted here.

The graph package is now named knowledge_graph. Backend server files are grouped under src/backend/server/, and pytest paths match the renamed package. Runtime imports and key package/data paths were updated to follow the new layout.

The old teacher_agent_web directory is empty. Windows would not remove it because another process is using it.

## Agent pipeline flow

1. `knowledge_graph/graph/syllabus_extract.py` turns an uploaded PDF into a course outline; normal pipeline runs can also read an existing outline from `src/data/courses/`.
2. `graph/decompose.py` uses that outline plus matching textbook chunks from PostgreSQL/pgvector to recursively build a topic tree; saves `tree.json`.
3. `graph/prereqs.py` asks the LLM to order sibling topics and expands those links to leaf-level prerequisites; saves `edges.json`.
4. `graph/atom_meta.py` grounds each atomic topic in retrieved book chunks and adds objective, difficulty, estimated time, type, misconceptions, and source IDs; saves `atoms.json`.
5. `graph/cross_branch.py` finds related topics across chapter branches and proposes cross-branch prerequisite links; saves `cross_edges.json`.
6. `graph/validate.py` checks coverage, provenance, cycles, and graph consistency; combines accepted local/cross links into `final_edges.json` and writes a report.
7. `graph/review.py` supports review edits and exports the atom/edge CSV. `graph/freeze.py` validates readiness and creates stable node IDs; `graph/neo4j_store.py` writes the versioned graph to Neo4j.
8. `simulate_kg.py` replays existing checkpoint outputs against an in-memory Neo4j-like store for offline inspection.

### Repository root

- .env — Local environment settings and credentials; values intentionally omitted from this inventory.
- .gitignore — Git ignore rules for local environments, caches, and generated files.
- .python-version — Selects the Python version used by version managers.
- PROJECT_FILE_INVENTORY.md — This exhaustive inventory, refreshed after moving source and data files.
- pyproject.toml — Python package metadata, runtime dependencies, build backend, and CLI entry point; uv_build expects this project configuration at the root.
- pytest.ini — Root-discovered pytest settings; pythonpath and testpaths target the relocated package under src/agent/gen_graph.
- README.md — Top-level project overview and setup/use instructions.
- uv.lock — Locked Python dependency versions for reproducible installs; kept beside pyproject.toml for uv.

### .idea

- .idea/.gitignore — IDE metadata ignore rules for this project.
- .idea/Bachelor-s-Project-I-LMS.iml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/modules.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/vcs.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/workspace.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.

### src/agent/gen_graph

- src/agent/gen_graph/simulate_kg.py — Simulates graph publishing from committed pipeline checkpoints without live services.

### src/agent/gen_graph/knowledge_graph

- src/agent/gen_graph/knowledge_graph/__init__.py — Package entry point; currently prints a basic greeting when run as a script.

### src/agent/gen_graph/knowledge_graph/__pycache__

- src/agent/gen_graph/knowledge_graph/__pycache__/__init__.cpython-312.pyc — Generated Python bytecode cache; safe to regenerate and not source code.

### src/agent/gen_graph/knowledge_graph/db

- src/agent/gen_graph/knowledge_graph/db/events.py — Writes structured LLM and pipeline events to PostgreSQL.
- src/agent/gen_graph/knowledge_graph/db/models.py — SQLAlchemy models for learning events and retrieved book chunks.
- src/agent/gen_graph/knowledge_graph/db/schema.sql — PostgreSQL schema and pgvector setup for project tables.
- src/agent/gen_graph/knowledge_graph/db/session.py — Loads database configuration and creates SQLAlchemy engine/session helpers.
- src/agent/gen_graph/knowledge_graph/db/vector_search.py — Embeds queries and retrieves relevant book chunks from pgvector.

### src/agent/gen_graph/knowledge_graph/graph

- src/agent/gen_graph/knowledge_graph/graph/atom_meta.py — Creates/loads learning atoms and enriches them with metadata from retrieved chunks.
- src/agent/gen_graph/knowledge_graph/graph/cross_branch.py — Finds and records useful relationships between separate course branches.
- src/agent/gen_graph/knowledge_graph/graph/decompose.py — Turns syllabus roots into a hierarchical learning-topic tree.
- src/agent/gen_graph/knowledge_graph/graph/freeze.py — Checks, assigns stable identities, and publishes a reviewed graph to Neo4j.
- src/agent/gen_graph/knowledge_graph/graph/neo4j_store.py — Neo4j driver, schema constraints, graph storage, and graph query helpers.
- src/agent/gen_graph/knowledge_graph/graph/paths.py — Central dataset/checkpoint path configuration, including LMS_DATASET selection.
- src/agent/gen_graph/knowledge_graph/graph/prereqs.py — Builds prerequisite relationships between learning atoms.
- src/agent/gen_graph/knowledge_graph/graph/review.py — Human review, edits, reports, and CSV export helpers.
- src/agent/gen_graph/knowledge_graph/graph/syllabus_extract.py — Extracts a structured course outline from textbook PDFs or lecture notes.
- src/agent/gen_graph/knowledge_graph/graph/syllabus.py — Parses course syllabus files and extracts root topics/objective.
- src/agent/gen_graph/knowledge_graph/graph/validate.py — Validates graph structure and produces validation reports.

### src/agent/gen_graph/knowledge_graph/graph/__pycache__

- src/agent/gen_graph/knowledge_graph/graph/__pycache__/neo4j_store.cpython-312.pyc — Generated Python bytecode cache; safe to regenerate and not source code.

### src/agent/gen_graph/knowledge_graph/llm

- src/agent/gen_graph/knowledge_graph/llm/__init__.py — Marks the LLM support package.
- src/agent/gen_graph/knowledge_graph/llm/client.py — Calls the configured LLM API, validates structured responses, and logs usage.
- src/agent/gen_graph/knowledge_graph/llm/schemas.py — Pydantic input/output schemas for graph-generation LLM calls.

### src/agent/gen_graph/knowledge_graph/scripts

- src/agent/gen_graph/knowledge_graph/scripts/chunk.ipynb — Jupyter notebook for loading/chunking source books and storing text/embeddings in PostgreSQL.

### src/agent/gen_graph/knowledge_graph/tests

- src/agent/gen_graph/knowledge_graph/tests/test_atom_meta.py — Automated tests for the atom meta behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_auto_fix.py — Automated tests for the auto fix behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_chunk_extract.py — Automated tests for the chunk extract behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_client.py — Automated tests for the client behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_cross_branch.py — Automated tests for the cross branch behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_freeze.py — Automated tests for the freeze behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_gate.py — Automated tests for the gate behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_identity.py — Automated tests for the identity behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_neo4j_store.py — Automated tests for the neo4j store behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_prereqs.py — Automated tests for the prereqs behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_review.py — Automated tests for the review behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_schemas.py — Automated tests for the schemas behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_syllabus_extract.py — Automated tests for the syllabus extract behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_validate.py — Automated tests for the validate behavior.

### src/backend/server

- src/backend/server/.gitignore — Git ignore rules for local environments, caches, and generated files.
- src/backend/server/check_database.py — Fast preflight for PostgreSQL chunks and Neo4j reachability.
- src/backend/server/index.js — HTTP server, static asset routes, database status, and PDF processing API.
- src/backend/server/package.json — Node web app package metadata and start script.
- src/backend/server/process_graph.py — Runs the Python graph pipeline for an uploaded PDF and exports CSV.
- src/backend/server/README.md — Web app setup, required database configuration, and processing behavior.

### src/data/courses

- src/data/courses/ai_engineering.md — Course syllabus text; numbered roots guide the graph decomposition stage.
- src/data/courses/computer_networks.md — Course syllabus text; numbered roots guide the graph decomposition stage.

### src/data/graph_runs/ai-engineering/checkpoints

- src/data/graph_runs/ai-engineering/checkpoints/atoms.json — Generated learning atoms with objectives, metadata, and source chunk references.
- src/data/graph_runs/ai-engineering/checkpoints/cross_edges.json — Generated links between related topics across branches.
- src/data/graph_runs/ai-engineering/checkpoints/edges.json — Generated prerequisite edges between learning atoms.
- src/data/graph_runs/ai-engineering/checkpoints/final_edges.json — Validated and finalized edge set for graph publication.
- src/data/graph_runs/ai-engineering/checkpoints/freeze_report.json — Final publish/freeze gate report, including provenance checks.
- src/data/graph_runs/ai-engineering/checkpoints/graph.mmd — Mermaid diagram of the generated graph.
- src/data/graph_runs/ai-engineering/checkpoints/nodes.csv — CSV export of graph nodes for review or interchange.
- src/data/graph_runs/ai-engineering/checkpoints/review_edits.json — Human review decisions and merge/edit instructions.
- src/data/graph_runs/ai-engineering/checkpoints/review_report.json — Summary of review findings and applied edits.
- src/data/graph_runs/ai-engineering/checkpoints/reviewed_atoms.json — Atoms after human review and edits.
- src/data/graph_runs/ai-engineering/checkpoints/reviewed_edges.json — Edges after human review and edits.
- src/data/graph_runs/ai-engineering/checkpoints/tree.json — Generated course/topic hierarchy from syllabus decomposition.
- src/data/graph_runs/ai-engineering/checkpoints/validation_report.json — Graph validation findings and gate results.

### src/data/graph_runs/computer-network/checkpoints

- src/data/graph_runs/computer-network/checkpoints/atoms.json — Generated learning atoms with objectives, metadata, and source chunk references.
- src/data/graph_runs/computer-network/checkpoints/cross_edges.json — Generated links between related topics across branches.
- src/data/graph_runs/computer-network/checkpoints/edges.json — Generated prerequisite edges between learning atoms.
- src/data/graph_runs/computer-network/checkpoints/final_edges.json — Validated and finalized edge set for graph publication.
- src/data/graph_runs/computer-network/checkpoints/tree.json — Generated course/topic hierarchy from syllabus decomposition.
- src/data/graph_runs/computer-network/checkpoints/validation_report.json — Graph validation findings and gate results.

### src/data/graph_runs/pattern-lecture-2/checkpoints

- src/data/graph_runs/pattern-lecture-2/checkpoints/atoms.json — Generated learning atoms with objectives, metadata, and source chunk references.
- src/data/graph_runs/pattern-lecture-2/checkpoints/edges.json — Generated prerequisite edges between learning atoms.
- src/data/graph_runs/pattern-lecture-2/checkpoints/final_edges.json — Validated and finalized edge set for graph publication.
- src/data/graph_runs/pattern-lecture-2/checkpoints/freeze_report.json — Final publish/freeze gate report, including provenance checks.
- src/data/graph_runs/pattern-lecture-2/checkpoints/graph.mmd — Mermaid diagram of the generated graph.
- src/data/graph_runs/pattern-lecture-2/checkpoints/nodes.csv — CSV export of graph nodes for review or interchange.
- src/data/graph_runs/pattern-lecture-2/checkpoints/review_edits.json — Human review decisions and merge/edit instructions.
- src/data/graph_runs/pattern-lecture-2/checkpoints/review_report.json — Summary of review findings and applied edits.
- src/data/graph_runs/pattern-lecture-2/checkpoints/reviewed_atoms.json — Atoms after human review and edits.
- src/data/graph_runs/pattern-lecture-2/checkpoints/reviewed_edges.json — Edges after human review and edits.
- src/data/graph_runs/pattern-lecture-2/checkpoints/tree.json — Generated course/topic hierarchy from syllabus decomposition.
- src/data/graph_runs/pattern-lecture-2/checkpoints/validation_report.json — Graph validation findings and gate results.

### src/data/neo4j_simulation

- src/data/neo4j_simulation/README.md — Documents the offline Neo4j simulation and its output files.
- src/data/neo4j_simulation/summary.json — Combined summary of simulated graph versions and counts.

### src/data/neo4j_simulation/ai-engineering

- src/data/neo4j_simulation/ai-engineering/graph_state.json — Cumulative simulated Neo4j state after publishing this course version.
- src/data/neo4j_simulation/ai-engineering/neo4j_load.cypher — Generated Cypher script to reproduce the simulated graph in Neo4j.
- src/data/neo4j_simulation/ai-engineering/report.json — Per-course simulation report with gate results, counts, and publish summary.
- src/data/neo4j_simulation/ai-engineering/version_state_v2.json — Simulated Neo4j nodes and relationships for this one graph version.

### src/data/neo4j_simulation/computer-network

- src/data/neo4j_simulation/computer-network/graph_state.json — Cumulative simulated Neo4j state after publishing this course version.
- src/data/neo4j_simulation/computer-network/neo4j_load.cypher — Generated Cypher script to reproduce the simulated graph in Neo4j.
- src/data/neo4j_simulation/computer-network/report.json — Per-course simulation report with gate results, counts, and publish summary.
- src/data/neo4j_simulation/computer-network/version_state_v3.json — Simulated Neo4j nodes and relationships for this one graph version.

### src/data/neo4j_simulation/pattern-lecture-2

- src/data/neo4j_simulation/pattern-lecture-2/graph_state.json — Cumulative simulated Neo4j state after publishing this course version.
- src/data/neo4j_simulation/pattern-lecture-2/neo4j_load.cypher — Generated Cypher script to reproduce the simulated graph in Neo4j.
- src/data/neo4j_simulation/pattern-lecture-2/report.json — Per-course simulation report with gate results, counts, and publish summary.
- src/data/neo4j_simulation/pattern-lecture-2/version_state_v1.json — Simulated Neo4j nodes and relationships for this one graph version.

### src/data/prompts

- src/data/prompts/atom_meta_prompts.py — Prompt templates for learning-atom metadata generation.
- src/data/prompts/cross_branch_prompts.py — Prompt templates for cross-branch relationship decisions.
- src/data/prompts/decompose_prompts.py — Prompt templates for syllabus/topic decomposition.
- src/data/prompts/prereq_prompts.py — Prompt templates for prerequisite classification.
- src/data/prompts/syllabus_extract_prompts.py — Prompt templates for PDF syllabus extraction and outline consolidation.

### src/frontend

- src/frontend/app.js — Browser UI behavior: file selection, storage status, upload, and CSV download.
- src/frontend/index.html — Web app page structure and form controls.
- src/frontend/styles.css — Web app layout, colors, and responsive styling.

## Cleanup performed

- Removed 2,030 regenerable cache JSON files and six cache folders that became empty; ignore rules now keep regenerated cache files out of Git.
- Kept graph checkpoints needed as saved/resumable graph state and review/publish artifacts.
- No application source contents were edited during the directory move.
