# Project file inventory

Updated snapshot after the source/data directory reorganization. It lists every file currently present outside .git/ and does not print secrets from .env.

Current working-tree snapshot: 112 files outside .git/. Cache deletions and file moves are pending Git changes; relocated paths appear as old-path deletions and new files until Git stages the moves.

.git/ is excluded because it contains Git internals, not project source files.

## New layout

- src/frontend/: website browser files (HTML, CSS, and browser JavaScript).
- src/backend/: Node HTTP server, Python status/processing scripts, and Node package metadata/docs.
- src/agent/gen_graph/bachelor_s_project_i_lms/: Python graph-generation package, scripts, and tests, preserving its internal package layout.
- src/agent/gen_graph/simulate_kg.py: offline graph-publishing simulator.
- src/data/prompts/: prompt-template Python modules, moved here as requested.
- src/data/courses/: sample course outlines.
- src/data/graph_runs/: saved graph checkpoints and review artifacts by dataset.
- src/data/neo4j_simulation/: saved simulation reports, states, and Cypher scripts.
- Root project configuration/docs remain outside src; .env and local IDE/bytecode files remain local.

File contents were moved without editing application code. Imports, package discovery, runtime data paths, web asset paths, and backend launch paths still refer to the previous layout and need a follow-up update before running from these new locations.

The old teacher_agent_web directory is empty. Windows would not remove it because another process is using it.

## Every file

### Repository root

- .env — Local environment settings and credentials; values intentionally omitted from this inventory.
- .gitignore — Git ignore rules for local environments, caches, and generated files.
- .python-version — Selects the Python version used by version managers.
- PROJECT_FILE_INVENTORY.md — This exhaustive inventory, refreshed after moving source and data files.
- pyproject.toml — Python package metadata, runtime dependencies, build backend, and CLI entry point.
- pytest.ini — Pytest configuration and test discovery settings.
- README.md — Top-level project overview and setup/use instructions.
- uv.lock — Locked Python dependency versions for reproducible installs.

### .idea

- .idea/.gitignore — IDE metadata ignore rules for this project.
- .idea/Bachelor-s-Project-I-LMS.iml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/modules.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/vcs.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/workspace.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.

### src/agent/gen_graph

- src/agent/gen_graph/simulate_kg.py — Simulates graph publishing from committed pipeline checkpoints without live services.

### src/agent/gen_graph/bachelor_s_project_i_lms

- src/agent/gen_graph/bachelor_s_project_i_lms/__init__.py — Package entry point; currently prints a basic greeting when run as a script.

### src/agent/gen_graph/bachelor_s_project_i_lms/__pycache__

- src/agent/gen_graph/bachelor_s_project_i_lms/__pycache__/__init__.cpython-312.pyc — Generated Python bytecode cache; safe to regenerate and not source code.

### src/agent/gen_graph/bachelor_s_project_i_lms/db

- src/agent/gen_graph/bachelor_s_project_i_lms/db/events.py — Writes structured LLM and pipeline events to PostgreSQL.
- src/agent/gen_graph/bachelor_s_project_i_lms/db/models.py — SQLAlchemy models for learning events and retrieved book chunks.
- src/agent/gen_graph/bachelor_s_project_i_lms/db/schema.sql — PostgreSQL schema and pgvector setup for project tables.
- src/agent/gen_graph/bachelor_s_project_i_lms/db/session.py — Loads database configuration and creates SQLAlchemy engine/session helpers.
- src/agent/gen_graph/bachelor_s_project_i_lms/db/vector_search.py — Embeds queries and retrieves relevant book chunks from pgvector.

### src/agent/gen_graph/bachelor_s_project_i_lms/graph

- src/agent/gen_graph/bachelor_s_project_i_lms/graph/atom_meta.py — Creates/loads learning atoms and enriches them with metadata from retrieved chunks.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/cross_branch.py — Finds and records useful relationships between separate course branches.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/decompose.py — Turns syllabus roots into a hierarchical learning-topic tree.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/freeze.py — Checks, assigns stable identities, and publishes a reviewed graph to Neo4j.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/neo4j_store.py — Neo4j driver, schema constraints, graph storage, and graph query helpers.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/paths.py — Central dataset/checkpoint path configuration, including LMS_DATASET selection.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/prereqs.py — Builds prerequisite relationships between learning atoms.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/review.py — Human review, edits, reports, and CSV export helpers.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/syllabus_extract.py — Extracts a structured course outline from textbook PDFs or lecture notes.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/syllabus.py — Parses course syllabus files and extracts root topics/objective.
- src/agent/gen_graph/bachelor_s_project_i_lms/graph/validate.py — Validates graph structure and produces validation reports.

### src/agent/gen_graph/bachelor_s_project_i_lms/graph/__pycache__

- src/agent/gen_graph/bachelor_s_project_i_lms/graph/__pycache__/neo4j_store.cpython-312.pyc — Generated Python bytecode cache; safe to regenerate and not source code.

### src/agent/gen_graph/bachelor_s_project_i_lms/llm

- src/agent/gen_graph/bachelor_s_project_i_lms/llm/__init__.py — Marks the LLM support package.
- src/agent/gen_graph/bachelor_s_project_i_lms/llm/client.py — Calls the configured LLM API, validates structured responses, and logs usage.
- src/agent/gen_graph/bachelor_s_project_i_lms/llm/schemas.py — Pydantic input/output schemas for graph-generation LLM calls.

### src/agent/gen_graph/bachelor_s_project_i_lms/scripts

- src/agent/gen_graph/bachelor_s_project_i_lms/scripts/chunk.ipynb — Jupyter notebook for loading/chunking source books and storing text/embeddings in PostgreSQL.

### src/agent/gen_graph/bachelor_s_project_i_lms/tests

- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_atom_meta.py — Automated tests for the atom meta behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_auto_fix.py — Automated tests for the auto fix behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_chunk_extract.py — Automated tests for the chunk extract behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_client.py — Automated tests for the client behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_cross_branch.py — Automated tests for the cross branch behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_freeze.py — Automated tests for the freeze behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_gate.py — Automated tests for the gate behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_identity.py — Automated tests for the identity behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_neo4j_store.py — Automated tests for the neo4j store behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_prereqs.py — Automated tests for the prereqs behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_review.py — Automated tests for the review behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_schemas.py — Automated tests for the schemas behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_syllabus_extract.py — Automated tests for the syllabus extract behavior.
- src/agent/gen_graph/bachelor_s_project_i_lms/tests/test_validate.py — Automated tests for the validate behavior.

### src/backend

- src/backend/.gitignore — Git ignore rules for local environments, caches, and generated files.
- src/backend/check_database.py — Fast preflight for PostgreSQL chunks and Neo4j reachability.
- src/backend/index.js — HTTP server, static asset routes, database status, and PDF processing API.
- src/backend/package.json — Node web app package metadata and start script.
- src/backend/process_graph.py — Runs the Python graph pipeline for an uploaded PDF and exports CSV.
- src/backend/README.md — Web app setup, required database configuration, and processing behavior.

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
