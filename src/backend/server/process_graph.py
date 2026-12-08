"""Chunk an uploaded PDF, persist it in PostgreSQL, and build its Neo4j graph."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _configure_console_encoding() -> None:
    """Keep Unicode model output printable in Windows subprocess consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


_configure_console_encoding()


def _die(stage: str, message: str) -> None:
    """Report a structured failure the Node server turns into a JSON error."""
    print("GRAPH_ERROR:" + json.dumps({"stage": stage, "error": message}), file=sys.stderr, flush=True)


def _short(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


_CURRENT_STAGE = "Starting graph processor"
_STAGE_STARTS = {
    "Checking storage": (6, "Checking PostgreSQL and Neo4j connections."),
    "Chunking uploaded PDF": (10, "Extracting text and splitting the PDF into chunks."),
    "Embedding and storing PDF chunks": (20, "Generating embeddings with Cloudflare Workers AI."),
    "Extracting course outline": (42, "Finding chapters and course topics."),
    "Creating learning graph": (50, "Building a topic tree from the course outline."),
    "Finding prerequisites": (72, "Finding prerequisite relationships between topics."),
    "Adding topic details": (77, "Adding objectives and source references to each topic."),
    "Building linear reading path": (92, "Walking the topic tree in table-of-contents order."),
    "Connecting related topics": (86, "Connecting related topics across chapters."),
    "Checking graph": (92, "Checking graph structure and removing invalid links."),
    "Storing graph in Neo4j": (96, "Uploading the finished graph to Neo4j."),
    "Storing linear course in Neo4j": (98, "Publishing the linear course atoms to Neo4j."),
    "Writing CSV": (99, "Preparing the downloadable CSV."),
    "Writing reading path": (99, "Preparing the downloadable reading path."),
}


def _progress(stage: str, percent: float, message: str) -> None:
    print(json.dumps({"event": "progress", "stage": stage, "percent": percent, "message": message}), flush=True)


# ----------------------------- database preflight -----------------------------

def _llm_config_error() -> str | None:
    """Return a message when the LLM endpoint is not configured, else None.

    Text generation and embeddings both use the configured Cloudflare account.
    """
    cloudflare_token = (os.environ.get("CLOUDFLARE_AUTH_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    account_id = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or os.environ.get("AGENT_CLOUDFLARE_ACCOUNT_ID") or "").strip()
    if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
        return "Set CLOUDFLARE_ACCOUNT_ID to your actual Cloudflare account ID in .env."
    if not cloudflare_token:
        return "CLOUDFLARE_AUTH_TOKEN is not set in .env. Add your Cloudflare API token and restart the server."
    return None


def _preflight() -> None:
    """Prepare PostgreSQL chunk storage and verify dependencies before LLM calls."""
    _stage("Checking storage")
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ModuleNotFoundError:
        pass
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        _die("Checking database", "DATABASE_URL is not set. Set it to the PostgreSQL URL and restart the server.")
        raise SystemExit(2)
    if not url.startswith(("postgresql://", "postgres://")):
        _die("Checking database", "DATABASE_URL does not look like a PostgreSQL URL.")
        raise SystemExit(2)

    llm_error = _llm_config_error()
    if llm_error:
        _die("Checking LLM configuration", llm_error)
        raise SystemExit(2)

    try:
        import psycopg
    except ModuleNotFoundError:
        _die("Checking database", "Python dependency is missing: psycopg. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS book_chunks (
                    id SERIAL PRIMARY KEY,
                    chunk_id VARCHAR(100) UNIQUE NOT NULL,
                    source_id VARCHAR(64),
                    source_title VARCHAR(255),
                    page_number INT NOT NULL,
                    content TEXT NOT NULL,
                    token_count INT NOT NULL,
                    embedding vector(1024)
                )"""
            )
            conn.execute("ALTER TABLE book_chunks ADD COLUMN IF NOT EXISTS source_id VARCHAR(64)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS book_chunks_embedding_idx "
                "ON book_chunks USING hnsw (embedding vector_cosine_ops)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS book_chunks_source_id_idx "
                "ON book_chunks (source_id)"
            )
    except psycopg.OperationalError as exc:
        _die("Checking database", f"Could not connect to the database: {_short(exc)} Check DATABASE_URL and that the database is reachable.")
        raise SystemExit(2)
    except psycopg.errors.InsufficientPrivilege:
        _die("Checking database", "The database user needs permission to create the pgvector extension and book_chunks table, and to write chunks.")
        raise SystemExit(2)

    try:
        import tiktoken  # noqa: F401
        import pypdf  # noqa: F401
    except ModuleNotFoundError:
        _die("Preparing PDF chunks", "A PDF processing dependency is missing. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    _preflight_neo4j()

    print("= PostgreSQL chunk storage ready", flush=True)


def _preflight_neo4j() -> None:
    """The generated graph is stored in Neo4j, so it must be reachable up front.

    Same fail-fast rule as the chunk store: a bad NEO4J_URI is caught before any
    LLM call is spent, with a message that names the variables to set.
    """
    try:
        import neo4j  # noqa: F401
    except ModuleNotFoundError:
        _die("Checking Neo4j", "Python dependency is missing: neo4j. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    try:
        with neo4j_store.open_session() as session:
            session.run("RETURN 1 AS ok").single()
    except neo4j_store.GraphStoreError as exc:
        _die("Checking Neo4j", str(exc))
        raise SystemExit(2)
    except Exception as exc:  # driver-level errors (auth, protocol, ...)
        _die("Checking Neo4j", f"Neo4j query failed: {_short(exc)}")
        raise SystemExit(2)

    print("= neo4j ok: graph store reachable", flush=True)


# ----------------------------- build the graph -----------------------------

def build_graph(pdf_path: Path, csv_path: Path, kind: str, course_name: str,
                mode: str = "knowledge_graph") -> None:
    web_root = Path(__file__).resolve().parent
    project_root = Path(os.environ.get("BACHELOR_PROJECT_DIR", web_root.parents[2])).resolve()
    package_src = project_root / "src" / "agent" / "gen_graph"
    if not (package_src / "knowledge_graph").is_dir():
        bundled_root = web_root / "script" / "Bachelor-s-Project-I-LMS"
        if (bundled_root / "src" / "agent" / "gen_graph" / "knowledge_graph").is_dir():
            project_root = bundled_root
            package_src = project_root / "src" / "agent" / "gen_graph"
    if not (package_src / "knowledge_graph").is_dir():
        raise FileNotFoundError(
            f"Bachelor project package was not found under {project_root}. "
            "Set BACHELOR_PROJECT_DIR to the project folder."
        )
    sys.path.insert(0, str(package_src))

    _preflight()

    from knowledge_graph.stages.stage_00_chunking import chunk_pdf
    from knowledge_graph.stages.stage_01_syllabus import syllabus_extract
    from knowledge_graph.stages.stage_02_retrieval import vector_search
    from knowledge_graph.llm import client as llm_client
    from knowledge_graph.db.models import BookChunk
    from knowledge_graph.db.session import SessionLocal
    import psycopg
    from pgvector.psycopg import register_vector

    # Event logging appends to the events table; this job only reads chunks, so
    # silence it (same seam the test suite uses).
    llm_client.log_event = lambda **_kwargs: 0

    _stage("Chunking uploaded PDF")
    source_id = chunk_pdf.document_id(pdf_path)
    _progress("Chunking uploaded PDF", 12, "Reading PDF pages and extracting text.")
    chunks = chunk_pdf.extract_chunks(
        pdf_path,
        progress_callback=lambda page, total, count: _progress(
            "Chunking uploaded PDF",
            12 + (6 * page / max(total, 1)),
            f"Extracted {count} chunks from page {page} of {total}.",
        ),
    )
    if not chunks:
        raise ValueError("No readable text was found in the PDF. Scanned PDFs need OCR before upload.")
    _progress("Chunking uploaded PDF", 18, f"Extracted {len(chunks)} text chunks from the PDF.")

    _stage("Embedding and storing PDF chunks")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        register_vector(conn)
        with conn.cursor() as cursor:
            _progress("Embedding and storing PDF chunks", 20, f"Requesting Cloudflare embeddings for {len(chunks)} chunks.")
            for batch_index, start in enumerate(range(0, len(chunks), 32), start=1):
                batch = chunks[start : start + 32]
                embeddings = vector_search.embed_many([chunk["content"] for chunk in batch])
                rows = [
                    (
                        chunk["chunk_id"], source_id, course_name, chunk["page_number"],
                        chunk["content"], chunk["token_count"], embedding,
                    )
                    for chunk, embedding in zip(batch, embeddings)
                ]
                cursor.executemany(
                    """INSERT INTO book_chunks
                       (chunk_id, source_id, source_title, page_number, content, token_count, embedding)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (chunk_id) DO UPDATE SET
                         source_id = EXCLUDED.source_id,
                         source_title = EXCLUDED.source_title,
                         page_number = EXCLUDED.page_number,
                         content = EXCLUDED.content,
                         token_count = EXCLUDED.token_count,
                         embedding = EXCLUDED.embedding""",
                    rows,
                )
                _progress(
                    "Embedding and storing PDF chunks",
                    20 + (20 * min(start + len(batch), len(chunks)) / max(len(chunks), 1)),
                    f"Embedded and saved chunks {min(start + len(batch), len(chunks))} of {len(chunks)} to PostgreSQL.",
                )
    print(f"= PostgreSQL stored {len(chunks)} chunks for this PDF", flush=True)
    _progress("Embedding and storing PDF chunks", 40, f"Stored {len(chunks)} chunks with embeddings in PostgreSQL.")

    # One shared work directory per upload, regardless of output mode, so the
    # shared Stages 0-5 (chunks, outline, tree, atoms) are reused when the user
    # switches between the knowledge graph and the linear reading path.
    workdir = csv_path.parent / "graph_work"
    workdir.mkdir(parents=True, exist_ok=True)
    course_file = workdir / "course.md"
    completed_dir = workdir / "completed"
    completed_dir.mkdir(parents=True, exist_ok=True)

    def stage_complete(stage: str) -> bool:
        return (completed_dir / f"{stage}.done").is_file()

    def mark_stage_complete(stage: str) -> None:
        (completed_dir / f"{stage}.done").write_text("done\n", encoding="utf-8")
    # Redirect the syllabus LLM cache too (module global, read at call time):
    # without this every upload writes cache files into the repo's courses/cache/.
    syllabus_extract.CACHE_DIR = workdir / "llm_cache" / "syllabus_extract"
    _stage("Extracting course outline")
    if not stage_complete("outline") or not course_file.exists():
        _progress("Extracting course outline", 44, "Reading the PDF outline, table of contents, and chapter headings.")
        syllabus_extract.extract_syllabus(pdf_path, kind, course_name, out_path=course_file)
        mark_stage_complete("outline")
        _progress("Extracting course outline", 48, "Course outline extracted.")
    else:
        _progress("Extracting course outline", 50, "Reusing the saved course outline.")

    from knowledge_graph.stages.stage_03_decomposition import decompose
    from knowledge_graph.stages.stage_04_prerequisites import prereqs
    from knowledge_graph.stages.stage_05_metadata import atom_meta
    from knowledge_graph.stages.stage_06_cross_branch import cross_branch
    from knowledge_graph.stages.stage_07_validation import validate
    from knowledge_graph.stages.stage_08_review_publish import freeze, neo4j_store, review
    checkpoints = workdir / "checkpoints"
    cache = workdir / "llm_cache"
    tree_path = checkpoints / "tree.json"
    atoms_path = checkpoints / "atoms.json"
    edges_path = checkpoints / "edges.json"
    cross_path = checkpoints / "cross_edges.json"
    final_edges_path = checkpoints / "final_edges.json"

    # Per-upload isolation: every stage's run() takes explicit checkpoint paths
    # (tree, edges, atoms, cross edges, final edges, report), so nothing is written
    # into the repository's shared checkpoints. Patch the values the stages read
    # as module globals to this upload's persistent course file and LLM caches.
    decompose.COURSE_FILE = course_file
    decompose.CACHE_DIR = cache / "decompose"
    atom_meta.CACHE_DIR = cache / "atom_meta"
    prereqs.CACHE_DIR = cache / "prereqs"
    cross_branch.CACHE_DIR = cache / "cross_branch"

    # Database-backed retrieval: decompose and atom_meta search book_chunks with
    # the real embedding model, exactly like the CLI pipeline (vector_search.search
    # minus the per-query print noise). atom_meta imports fetch_chunks by value,
    # so both module globals must be patched.
    def db_fetch(query: str, k: int = 8) -> list[dict]:
        qvec = vector_search.embed(query)
        from sqlalchemy.exc import OperationalError
        from knowledge_graph.db.session import SessionLocal
        from knowledge_graph.db.models import BookChunk
        last_error = None
        for _attempt in range(2):
            db = SessionLocal()
            try:
                rows = (
                    db.query(BookChunk)
                    .filter(BookChunk.source_id == source_id)
                    .order_by(BookChunk.embedding.cosine_distance(qvec))
                    .limit(k)
                    .all()
                )
                return [{"chunk_id": c.chunk_id, "page": c.page_number, "text": c.content} for c in rows]
            except OperationalError as exc:
                # The Supabase pooler can close a pooled connection while the
                # LLM call runs; retry once with a fresh connection.
                last_error = exc
            finally:
                db.close()
        raise last_error

    decompose.fetch_chunks = db_fetch
    atom_meta.fetch_chunks = db_fetch

    _stage("Creating learning graph")
    graph_progress = {"percent": 50.0}

    def report_graph_chapter(completed: int, total: int, root: str) -> None:
        graph_progress["percent"] = 50 + 22 * completed / max(total, 1)
        _progress(
            "Creating learning graph",
            graph_progress["percent"],
            f"Processed {completed} of {total} chapters. Current chapter: {root}.",
        )

    def report_graph_topic(title: str, depth: int) -> None:
        _progress(
            "Creating learning graph",
            graph_progress["percent"],
            f"Analyzing topic at depth {depth}: {title}.",
        )

    if not stage_complete("tree"):
        decompose.run(
            resume=True,
            tree_path=tree_path,
            progress_callback=report_graph_chapter,
            topic_callback=report_graph_topic,
        )
        mark_stage_complete("tree")
    else:
        _progress("Creating learning graph", 72, "Reusing the saved learning graph tree.")
    _stage("Finding prerequisites")
    if not stage_complete("prerequisites") or not edges_path.exists():
        _progress("Finding prerequisites", 73, "Checking prerequisite links between topics in each chapter.")
        local_edges = prereqs.run(tree_path=tree_path, edges_path=edges_path)
        mark_stage_complete("prerequisites")
        _progress("Finding prerequisites", 76, f"Found {len(local_edges)} prerequisite links.")
    else:
        _progress("Finding prerequisites", 77, "Reusing saved prerequisite relationships.")
    _stage("Adding topic details")
    if not stage_complete("metadata") or not atoms_path.exists():
        _progress("Adding topic details", 78, "Writing learning objectives and source references for each topic.")
        _tree, n_flagged = atom_meta.run(
            fetch=lambda query: db_fetch(query),
            tree_path=tree_path,
            atoms_path=atoms_path,
        )
        mark_stage_complete("metadata")
        n_atoms = len(json.loads(atoms_path.read_text(encoding="utf-8")))
        detail = f"Added objectives and sources to {n_atoms} topics"
        detail += f"; {n_flagged} flagged for review." if n_flagged else "."
        _progress("Adding topic details", 85, detail)
    else:
        _progress("Adding topic details", 86, "Reusing saved topic details.")

    # Two outputs share Stages 0-5. The linear mode walks the topic tree in book
    # order and publishes its atoms (no prerequisite edges) so the tutor can
    # teach them; the knowledge-graph mode continues with prerequisites,
    # cross-branch links, validation, and the Neo4j publish.
    if mode == "linear":
        _stage("Building linear reading path")
        from knowledge_graph.stages.stage_09_linear_traversal import linear

        reading_json = workdir / "reading_path.json"
        if not stage_complete("linear") or not csv_path.exists() or not reading_json.exists():
            _progress("Building linear reading path", 92,
                      "Walking the topic tree in table-of-contents order.")
            steps = linear.run(
                tree_path=tree_path,
                atoms_path=atoms_path,
                json_path=reading_json,
                csv_path=csv_path,
            )
            mark_stage_complete("linear")
            _progress("Writing reading path", 99,
                      f"Built a linear reading path with {len(steps)} steps.")
        else:
            _progress("Writing reading path", 99, "Reusing the saved linear reading path.")

        # The tutor still needs the atom list to teach and test the course, so
        # publish the linear atoms (without prerequisite edges) to Neo4j. A
        # separate marker keeps this version distinct from a knowledge-graph
        # publish of the same PDF.
        _stage("Storing linear course in Neo4j")
        atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
        unique_atoms, _id_map = freeze.dedupe_atoms(atoms)
        with neo4j_store.open_session() as session:
            latest = session.run(
                "MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'}) "
                "RETURN g.mode AS mode ORDER BY g.version DESC LIMIT 1",
                source_id=source_id,
            ).single()
            already_linear = latest is not None and latest["mode"] == "linear"
            if not already_linear:
                version = neo4j_store.next_version(session)
                node_rows, _ = freeze.build_node_rows(unique_atoms, version)
                published = neo4j_store.store_graph(
                    session, node_rows, [], version,
                    course=course_name, kind=kind, notes="linear reading path",
                    source_id=source_id, mode="linear",
                )
                mark_stage_complete("neo4j_linear")
                _progress(
                    "Storing linear course in Neo4j",
                    99,
                    f"Stored linear course version {version}: {published['n_nodes']} atoms, "
                    f"{published['n_topics']} chapters.",
                )
            else:
                neo4j_store.bind_source_id(session, source_id)
                _progress("Storing linear course in Neo4j", 99,
                          "This linear course was already stored in Neo4j.")
        return

    _stage("Connecting related topics")
    if not stage_complete("cross_branch") or not cross_path.exists():
        _progress("Connecting related topics", 87, "Comparing topics across chapters to find related material.")
        cross_edges, _hist = cross_branch.run(
            embed_fn=vector_search.embed,
            atoms_path=atoms_path,
            edges_path=cross_path,
        )
        mark_stage_complete("cross_branch")
        _progress("Connecting related topics", 91, f"Kept {len(cross_edges)} cross-chapter links.")
    else:
        _progress("Connecting related topics", 92, "Reusing saved cross-topic relationships.")
    _stage("Checking graph")
    if not stage_complete("validation") or not final_edges_path.exists():
        _progress("Checking graph", 93, "Removing cycles and redundant links, then checking coverage.")
        report = validate.run(
            embed_fn=vector_search.embed,
            tree_path=tree_path,
            atoms_path=atoms_path,
            local_path=edges_path,
            cross_path=cross_path,
            final_path=final_edges_path,
            report_path=checkpoints / "validation_report.json",
        )
        mark_stage_complete("validation")
        _progress(
            "Checking graph",
            95,
            f"Checked {report['n_atoms']} topics and {report['n_edges_in']} links; "
            f"removed {len(report['cycle_edges_removed'])} cycles and "
            f"{len(report['redundant_edges_removed'])} redundant links.",
        )
    else:
        _progress("Checking graph", 96, "Reusing the validated graph.")

    atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
    edges = json.loads(final_edges_path.read_text(encoding="utf-8"))

    # The generated knowledge graph is stored in Neo4j, not in the PostgreSQL
    # database: one frozen (:GraphVersion) per upload, with (:Topic), (:Atom)
    # and [:PREREQUISITE_OF] edges. Stable node ids come from the freeze
    # identity (objective + provenance hash), so re-uploads stay comparable.
    _stage("Storing graph in Neo4j")
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    if not stage_complete("neo4j"):
        unique_atoms, id_map = freeze.dedupe_atoms(atoms)
        with neo4j_store.open_session() as session:
            version = neo4j_store.next_version(session)
            node_rows, _ = freeze.build_node_rows(unique_atoms, version)
            edge_rows = freeze.build_edge_rows(edges, id_map, version)
            # merged duplicates can alias edges: drop resulting self-loops and
            # keep the best edge per pair (the review phase's merge rules)
            edge_rows = freeze.dedupe_edges(
                [e for e in edge_rows if e["from_id"] != e["to_id"]]
            )
            published = neo4j_store.store_graph(
                session, node_rows, edge_rows, version,
                course=course_name, kind=kind, source_id=source_id,
                mode="knowledge_graph",
            )
        mark_stage_complete("neo4j")
        print(f"= stored in Neo4j: graph version {version} "
              f"({published['n_nodes']} atoms, {published['n_edges']} edges, "
              f"{published['n_topics']} topics)", flush=True)
        _progress(
            "Storing graph in Neo4j",
            98,
            f"Stored graph version {version}: {published['n_nodes']} atoms, "
            f"{published['n_edges']} links, {published['n_topics']} topics.",
        )
    else:
        with neo4j_store.open_session() as session:
            neo4j_store.bind_source_id(session, source_id)
        _progress("Storing graph in Neo4j", 99, "This graph was already stored in Neo4j.")

    _stage("Writing CSV")
    review.export_nodes_csv(atoms, edges, csv_path)
    mark_stage_complete("csv")
    _progress("Writing CSV", 99, f"Wrote {len(atoms)} topics and {len(edges)} links to the CSV.")


def _stage(value: str) -> None:
    global _CURRENT_STAGE
    _CURRENT_STAGE = value
    start, message = _STAGE_STARTS.get(value, (5, value))
    _progress(value, start, message)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a graph CSV from an uploaded PDF")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kind", required=True, choices=("textbook", "lecture_notes"))
    parser.add_argument("--name", required=True)
    parser.add_argument("--mode", choices=("knowledge_graph", "linear"),
                        default="knowledge_graph",
                        help="knowledge_graph publishes prerequisites to Neo4j; "
                             "linear writes a table-of-contents reading path")
    args = parser.parse_args()
    try:
        _progress("Starting graph processor", 5, "PDF received. Starting processing.")
        build_graph(args.source, args.output, args.kind, args.name, args.mode)
        done = ("Linear course ready. Start teaching from the roadmap." if args.mode == "linear"
                else "Graph saved to Neo4j and CSV is ready.")
        _progress("Complete", 100, done)
    except SystemExit:
        # Preflight failures (SystemExit(2)) already printed their structured
        # GRAPH_ERROR; propagate the non-zero exit code so the server reports
        # the real reason instead of treating the job as a silent success.
        raise
    except Exception as exc:
        if isinstance(exc, ModuleNotFoundError):
            message = f"Python dependency is missing: {exc.name}. Install the project dependencies with uv sync."
        elif isinstance(exc, ValueError):
            message = str(exc)
        elif any(token in str(exc).lower() for token in ("cloudflare", "api token", "api key")):
            message = str(exc)
        elif type(exc).__name__ == "RateLimitError" or "429" in str(exc):
            message = (
                "The LLM provider rate-limited the request (429). Wait a minute and retry; "
                "the run resumes from its saved checkpoint."
            )
        elif type(exc).__name__ == "GraphStoreError":
            # neo4j_store.GraphStoreError without importing it here: the graph
            # was rejected (duplicate ids, dangling edge, existing version).
            message = f"The generated graph was rejected by Neo4j storage: {exc}"
        else:
            message = "The processing step failed. Check the server logs and API configuration."
        _die(_CURRENT_STAGE, message)
        raise


if __name__ == "__main__":
    main()
