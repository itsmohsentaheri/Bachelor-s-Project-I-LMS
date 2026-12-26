# Agent packages

`src/agent/` contains the Python domain logic used by the web backend: knowledge-graph generation, learner onboarding and teaching, assessments, and model-facing tool contracts. The Node/Python integration layer that launches these packages is in `src/backend/server/`.

## Packages

- `gen_graph/knowledge_graph/` builds, validates, and publishes a course graph or a linear reading path. Ordered pipeline implementations and prompt templates are grouped under `stages/`; shared paths, chunk storage, database support, and LLM client/schema code live at package level in `paths.py`, `chunk_store.py`, `db/`, and `llm/`.
- `process/` contains learner-facing onboarding, quizzes, adaptive course planning, teaching, and book-grounded assessment. The stage entry points are under `process/stages/`.
- `tools/` defines the tutor's tool schemas and guidance. Implementations and permission checks live in the backend's `tutor/agent_tools.py`. Shared PDF, chunk, and evidence code lives in `gen_graph/knowledge_graph/sources/`.

## Data flow

The backend extracts chunks from the uploaded PDF, generates embeddings, and stores them in the CSV chunk store. Graph retrieval is scoped to the document ID derived from the PDF content. The graph package uses those passages to create grounded course structure and publishes graph versions to Neo4j. The process package later reads the published graph and source passages to teach and assess one learner. Chat-specific plans and progress are persisted by the backend under `.agent_chats/`.

Stages 0–5 of graph generation are shared. Knowledge-graph mode continues through prerequisite generation, cross-branch relationships, validation, and review/publication. Linear mode follows table-of-contents order. See [`GENGRAPH.MD`](GENGRAPH.MD) and [`PROCESS.MD`](PROCESS.MD).

## Tests

Graph tests are in `gen_graph/knowledge_graph/tests/`; learner-process tests are in `process/tests/`. Run them from the repository root with `pytest` after installing the dependencies defined by `pyproject.toml`.
