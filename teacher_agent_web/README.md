# Teacher Agent web app

The web app accepts PDF textbooks or lecture notes. After upload, choose the document type, enter the course name, and select **Build learning graph**. The PDF is used to extract the course outline; the graph itself is built from the **book chunks already stored in your pgvector database** (`book_chunks`, populated by `chunk.ipynb`), retrieved with the project's real embedding model (`BAAI/bge-large-en-v1.5`). The server returns the generated node graph as a downloadable CSV — and stores it in **Neo4j** as a knowledge graph.

## Storage

Two stores are involved:

- **PostgreSQL + pgvector** (`book_chunks`) — the retrieval source the graph is grounded in. Read-only during processing.
- **Neo4j** — where the generated knowledge graph is stored: one `(:GraphVersion)` per build (frozen, with course name and document kind), the full course hierarchy `(:Course)-[:HAS_TOPIC]->(:Topic)-[:HAS_SECTION]->(:Section)-[:PART_OF]<- (:Atom)`, typed relationships `[:PREREQUISITE_OF]`, `[:RELATED_TO]`, `[:CONTRASTS_WITH]`, `[:HAS_MISCONCEPTION]` and `[:GROUNDED_IN]`, plus `(:Misconception)` and `(:SourceChunk)` nodes. Atoms keep their `source_ref` chunk ids (now first-class `GROUNDED_IN` edges), so every atom stays traceable back into `book_chunks`.

Set the Neo4j connection in the repository root's `.env`:

```
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=change-me
NEO4J_DATABASE=neo4j
```

All four have local defaults (`bolt://localhost:7687`, `neo4j`, `password`, `neo4j`); override what differs. The quickest local server (Neo4j 5 or newer):

```bash
docker run --name neo4j -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/change-me neo4j:5
```

Uniqueness constraints (`Course(course_id)`, `GraphVersion(version)`, `Topic(graph_version, title)`, `Section(graph_version, section_id)`, `Atom(node_id, graph_version)`, `Misconception(graph_version, misconception_id)`, `SourceChunk(chunk_id)`) and lookup indexes are created automatically on the first store. The pipeline's Phase 8 `freeze.py` publishes through the same store, so the CLI pipeline and the web app write the same graph model.

## Run locally

Requirements: Node.js and Python 3.12 or newer.

1. From the repository root, install the Python project's dependencies: `uv sync`, plus the embedding stack: `uv pip install sentence-transformers`.
2. Set `OPENROUTER_API_KEY`, `DATABASE_URL` **and** the `NEO4J_*` variables in the repository root's `.env` file. `DATABASE_URL` must point at the pgvector database that `chunk.ipynb` filled (the same URL the notebooks use); the `NEO4J_*` values must point at a reachable Neo4j 5+ server.
3. The first graph build downloads the embedding model (~1.3 GB) into your HuggingFace cache; later runs load it from cache.
4. From this directory (`teacher_agent_web`), run `npm install` then `npm start`.
5. Open `http://localhost:3000`. The page shows a **storage status** line; it must say "Storage ready" (book chunks + Neo4j) before an upload can be processed.

The Python executable is found via the `PATH` (`python3` first on Linux/macOS, `python` on Windows). Set the `PYTHON` environment variable to override it, and `BACHELOR_PROJECT_DIR` to point at the Bachelor project folder if the web app is deployed separately from it.

Notes:

- The upload endpoint accepts PDF files up to 20 MB.
- Processing runs on the server and can take several minutes (many LLM calls).
- Each request's graph checkpoints and LLM caches are isolated in a temporary directory and removed after processing; nothing is written into the repository's committed course checkpoints.
- The job only **reads** `book_chunks` (and never appends to `events`); each search embeds the query with the same model the notebooks used, so vectors are compatible.
- If `DATABASE_URL` is missing, unreachable, or `book_chunks` is empty, uploads fail fast with a specific message — before any LLM call is spent. The same fail-fast rule applies to an unreachable Neo4j server: the store is probed up front, and the upload fails before any LLM call is spent.
- A successful build stores one frozen graph version in Neo4j and still offers the CSV download (the human-review artifact).
