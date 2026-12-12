# Project file inventory

Updated for the staged agent layout. This lists the project files outside `.git/`; `.env` values are intentionally omitted.

## Layout

- `src/frontend/`: website browser files.
- `src/backend/server/`: Node web server and its Python request/preflight scripts.
- `src/agent/gen_graph/knowledge_graph/stages/`: ordered pipeline code; every stage directory contains its implementation and `README.md`, including PDF chunking.
- `src/agent/gen_graph/knowledge_graph/db/` and `llm/`: shared database and model-client support.
- `src/data/courses/`, `graph_runs/`, and `neo4j_simulation/`: source outlines and saved graph/simulation artifacts. Prompts now live beside their stage code.

The PDF upload flow writes its intermediate files under an OS temporary `course-outline-*` directory and returns a CSV download. The user chooses a prerequisite knowledge graph (Stages 6-8, stored in Neo4j) or a linear reading path (Stage 9). See the Stage 8 and Stage 9 READMEs for the complete output lists.

### .idea

- .idea/.gitignore — Git ignore rules for local environments, caches, and generated files.
- .idea/Bachelor-s-Project-I-LMS.iml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/modules.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/vcs.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.
- .idea/workspace.xml — IDE project/workspace metadata; used only by the local JetBrains IDE.

### Repository root

- .env — Local environment settings and credentials; values intentionally omitted.
- .gitignore — Git ignore rules for local environments, caches, and generated files.
- .python-version — Selects the Python version used by version managers.
- PROJECT_FILE_INVENTORY.md — This exhaustive inventory, refreshed after moving source and data files.
- pyproject.toml — Python package metadata, runtime dependencies, and build backend; uv_build expects this project configuration at the root.
- pytest.ini — Root-discovered pytest settings; pythonpath and testpaths cover graph and learner-process tests.
- README.md — Top-level project layout, storage, and setup overview.
- uv.lock — Locked Python dependency versions for reproducible installs; kept beside pyproject.toml for uv.

### src/agent

- src/agent/README.md — Agent structure and PDF workflow overview.

### src/agent/gen_graph/knowledge_graph

- src/agent/gen_graph/knowledge_graph/__init__.py — Marks the knowledge_graph Python package.
- src/agent/gen_graph/knowledge_graph/chunk_store.py — CSV-backed chunk storage (save/load/search/migrate) with in-memory caching and cosine retrieval.
- src/agent/gen_graph/knowledge_graph/paths.py — Central dataset/checkpoint path configuration, including LMS_DATASET selection.

### src/agent/gen_graph/knowledge_graph/db

- src/agent/gen_graph/knowledge_graph/db/events.py — Writes structured LLM and pipeline events to PostgreSQL.
- src/agent/gen_graph/knowledge_graph/db/models.py — Legacy SQLAlchemy model kept for compatibility; uploaded chunks now live in CSV files.
- src/agent/gen_graph/knowledge_graph/db/schema.sql — PostgreSQL schema for LMS tables (chunks moved to the CSV chunk store).
- src/agent/gen_graph/knowledge_graph/db/session.py — Loads database configuration and creates SQLAlchemy engine/session helpers.

### src/agent/gen_graph/knowledge_graph/llm

- src/agent/gen_graph/knowledge_graph/llm/__init__.py — Marks the LLM support package.
- src/agent/gen_graph/knowledge_graph/llm/client.py — Calls the configured LLM API, validates structured responses, and logs usage.
- src/agent/gen_graph/knowledge_graph/llm/schemas.py — Pydantic input/output schemas for graph-generation LLM calls.

### src/agent/gen_graph/knowledge_graph/stages

- src/agent/gen_graph/knowledge_graph/stages/__init__.py — Marks the ordered pipeline stages package.

### src/agent/gen_graph/knowledge_graph/stages/stage_00_chunking

- src/agent/gen_graph/knowledge_graph/stages/stage_00_chunking/__init__.py — Marks the PDF chunking stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_00_chunking/README.md — Stage 0 guide: split the uploaded PDF into chunks for backend storage.
- src/agent/gen_graph/knowledge_graph/stages/stage_00_chunking/chunk_pdf.py — Extracts page-aware overlapping PDF chunks and reports page-level progress to the backend.

### src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus

- src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus/README.md — Stage 1 guide: PDF intake and course outline extraction.
- src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus/syllabus.py — Parses course syllabus files and extracts root topics/objective.
- src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus/syllabus_extract.py — Extracts a structured course outline from textbook PDFs or lecture notes.
- src/agent/gen_graph/knowledge_graph/stages/stage_01_syllabus/syllabus_extract_prompts.py — Prompt templates for PDF syllabus extraction and outline consolidation.

### src/agent/gen_graph/knowledge_graph/stages/stage_02_retrieval

- src/agent/gen_graph/knowledge_graph/stages/stage_02_retrieval/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_02_retrieval/README.md — Stage 2 guide: embedding model and CSV chunk-store retrieval.
- src/agent/gen_graph/knowledge_graph/stages/stage_02_retrieval/vector_search.py — Embeds queries and retrieves relevant book chunks from the CSV chunk store.

### src/agent/gen_graph/knowledge_graph/stages/stage_03_decomposition

- src/agent/gen_graph/knowledge_graph/stages/stage_03_decomposition/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_03_decomposition/decompose.py — Turns syllabus roots into a hierarchical learning-topic tree and reports chapter/topic progress.
- src/agent/gen_graph/knowledge_graph/stages/stage_03_decomposition/decompose_prompts.py — Prompt templates for syllabus/topic decomposition.
- src/agent/gen_graph/knowledge_graph/stages/stage_03_decomposition/README.md — Stage 3 guide: create the syllabus topic tree.

### src/agent/gen_graph/knowledge_graph/stages/stage_04_prerequisites

- src/agent/gen_graph/knowledge_graph/stages/stage_04_prerequisites/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_04_prerequisites/prereq_prompts.py — Prompt templates for prerequisite classification.
- src/agent/gen_graph/knowledge_graph/stages/stage_04_prerequisites/prereqs.py — Builds prerequisite relationships between learning atoms.
- src/agent/gen_graph/knowledge_graph/stages/stage_04_prerequisites/README.md — Stage 4 guide: generate local prerequisite edges.

### src/agent/gen_graph/knowledge_graph/stages/stage_05_metadata

- src/agent/gen_graph/knowledge_graph/stages/stage_05_metadata/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_05_metadata/atom_meta.py — Creates/loads learning atoms and enriches them with metadata from retrieved chunks.
- src/agent/gen_graph/knowledge_graph/stages/stage_05_metadata/atom_meta_prompts.py — Prompt templates for learning-atom metadata generation.
- src/agent/gen_graph/knowledge_graph/stages/stage_05_metadata/README.md — Stage 5 guide: enrich atomic topics with grounded metadata.

### src/agent/gen_graph/knowledge_graph/stages/stage_06_cross_branch

- src/agent/gen_graph/knowledge_graph/stages/stage_06_cross_branch/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_06_cross_branch/cross_branch.py — Finds and records useful relationships between separate course branches.
- src/agent/gen_graph/knowledge_graph/stages/stage_06_cross_branch/cross_branch_prompts.py — Prompt templates for cross-branch relationship decisions.
- src/agent/gen_graph/knowledge_graph/stages/stage_06_cross_branch/README.md — Stage 6 guide: find relationships across syllabus branches.

### src/agent/gen_graph/knowledge_graph/stages/stage_07_validation

- src/agent/gen_graph/knowledge_graph/stages/stage_07_validation/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_07_validation/README.md — Stage 7 guide: validate the graph and finalize edges.
- src/agent/gen_graph/knowledge_graph/stages/stage_07_validation/validate.py — Validates graph structure and produces validation reports.

### src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish

- src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish/__init__.py — Marks this pipeline stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish/freeze.py — Checks, assigns stable identities, and publishes a reviewed graph to Neo4j.
- src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish/neo4j_store.py — Neo4j driver, schema constraints, graph storage, and graph query helpers.
- src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish/README.md — Stage 8 guide: review/publish helpers, CSV export, and PDF outputs.
- src/agent/gen_graph/knowledge_graph/stages/stage_08_review_publish/review.py — Human review, edits, reports, and CSV export helpers.

### src/agent/gen_graph/knowledge_graph/stages/stage_09_linear_traversal

- src/agent/gen_graph/knowledge_graph/stages/stage_09_linear_traversal/__init__.py — Marks the linear-reading-path stage as a Python package.
- src/agent/gen_graph/knowledge_graph/stages/stage_09_linear_traversal/linear.py — Builds the table-of-contents reading path from tree/atoms checkpoints or a published Neo4j graph.
- src/agent/gen_graph/knowledge_graph/stages/stage_09_linear_traversal/README.md — Stage 9 guide: the linear output mode, ordering rules, and CSV/JSON artifacts.

### src/agent/gen_graph/knowledge_graph/tests

- src/agent/gen_graph/knowledge_graph/tests/test_atom_meta.py — Automated tests for the atom meta behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_client.py — Automated tests for the client behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_cross_branch.py — Automated tests for the cross branch behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_freeze.py — Automated tests for the freeze behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_gate.py — Automated tests for the gate behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_identity.py — Automated tests for the identity behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_linear.py — Automated tests for the linear reading-path traversal.
- src/agent/gen_graph/knowledge_graph/tests/test_neo4j_store.py — Automated tests for the neo4j store behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_prereqs.py — Automated tests for the prereqs behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_review.py — Automated tests for the review behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_schemas.py — Automated tests for the schemas behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_syllabus_extract.py — Automated tests for the syllabus extract behavior.
- src/agent/gen_graph/knowledge_graph/tests/test_validate.py — Automated tests for the validate behavior.

### src/agent/process

- src/agent/process/README.md — Learner assessment stage order and course flows.
- src/agent/process/stages/stage_00_onboarding/ — Adaptive learner interview and personalized plan (`onboarding.py`).
- src/agent/process/stages/stage_01_quiz.py — Document-wide opening and final quizzes.
- src/agent/process/stages/stage_02_03_course.py — Adaptive unit teaching, atom tests, chapter quizzes, expansion, and progression.
- src/agent/process/stages/stage_02_adaptive_teaching/ — Chapter scoring, unit grouping, teaching plans, depth-aware lessons, and expansion prompts (`config.py`, `chapter_analyzer.py`, `grouping.py`, `planner.py`, `teacher.py`, `README.md`).
- src/agent/process/stages/stage_03_assessment/ — Book-grounded question selection (`book_questions.py`).
- src/agent/process/tests/ — Version-controlled unit tests for onboarding, lessons, assessments, outlines, and adaptive teaching (`test_adaptive_scoring.py`, `test_adaptive_grouping.py`, `test_adaptive_planner.py`, `test_adaptive_course.py`).

### src/backend/server

- src/backend/server/.gitignore — Git ignore rules for local environments, caches, and generated files.
- src/backend/server/check_database.py — Fast PostgreSQL and Neo4j connectivity preflight.
- src/backend/server/index.js — HTTP server, static assets, database status, PDF processing, progress polling, and processor output logging.
- src/backend/server/package.json — Node web app package metadata and start script.
- src/backend/server/process_graph.py — Runs the PDF chunk, embedding, graph, Neo4j, and CSV stages and streams structured progress to the server.
- src/backend/server/README.md — Backend setup, two-store layout, and PDF upload flow.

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

- src/data/neo4j_simulation/README.md — Top-level project layout, storage, and setup overview.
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

### src/frontend

- src/frontend/app.js — Browser UI behavior: file selection, storage status, upload progress, pipeline progress polling, and CSV download.
- src/frontend/index.html — Web app page structure, form controls, and live processing progress display.
- src/frontend/styles.css — Web app layout, colors, responsive styling, and processing progress bar.

## Cleanup

- Removed 2,030 regenerable cache JSON files and six cache directories in the earlier cleanup.
- Removed the greeting-only package command, the orphan test for a missing auto-fix module, and generated Python bytecode caches.
- Kept distinct stage modules separate because they have different responsibilities and checkpoint contracts; no merge would simplify the pipeline.


