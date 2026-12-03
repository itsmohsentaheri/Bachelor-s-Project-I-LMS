"""Run the Bachelor project graph pipeline for one uploaded PDF.

Chunk retrieval searches the user's pgvector database (``book_chunks``) — the
same store the notebooks populate — using the project's real embedding model
(BAAI/bge-large-en-v1.5). The uploaded PDF is only used to extract the course
outline (syllabus); every stage that needs content grounding reads the DB.
The generated knowledge graph itself is stored in **Neo4j** (one graph
version per upload); the CSV download remains the review artifact.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _die(stage: str, message: str) -> None:
    """Report a structured failure the Node server turns into a JSON error."""
    print("GRAPH_ERROR:" + json.dumps({"stage": stage, "error": message}), file=sys.stderr, flush=True)


def _short(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


# ----------------------------- database preflight -----------------------------

def _preflight() -> None:
    """Fail fast, with a specific message, before any LLM call is spent.

    The graph modules import a SQLAlchemy engine at module load, so this runs
    before that import and checks every assumption the job depends on:
    DATABASE_URL present and PostgreSQL-shaped, the book_chunks table reachable,
    at least one chunk with an embedding, the embedding model importable, and
    the Neo4j server the generated graph is stored in reachable.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        # The graph modules call load_dotenv() only at import time, which is after
        # this check: load the project's .env here so a URL that lives only in the
        # file (not the shell) is still seen. The child runs with cwd = project root.
        try:
            from dotenv import load_dotenv
            load_dotenv()
            url = os.environ.get("DATABASE_URL", "").strip()
        except ModuleNotFoundError:
            pass
    if not url:
        _die("Checking database", "DATABASE_URL is not set. The graph is built from the chunks in your database — set DATABASE_URL to the pgvector database URL (the one chunk.ipynb filled) and restart the server.")
        raise SystemExit(2)
    if not url.startswith(("postgresql://", "postgres://")):
        _die("Checking database", "DATABASE_URL does not look like a PostgreSQL URL. The graph pipeline needs the pgvector database that chunk.ipynb populated.")
        raise SystemExit(2)

    try:
        import psycopg
    except ModuleNotFoundError:
        _die("Checking database", "Python dependency is missing: psycopg. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            count = conn.execute("SELECT COUNT(*) FROM book_chunks").fetchone()[0]
            embedded = conn.execute(
                "SELECT COUNT(*) FROM book_chunks WHERE embedding IS NOT NULL"
            ).fetchone()[0]
    except psycopg.OperationalError as exc:
        _die("Checking database", f"Could not connect to the database: {_short(exc)} Check DATABASE_URL and that the database is reachable.")
        raise SystemExit(2)
    except psycopg.errors.UndefinedTable:
        _die("Checking database", "The book_chunks table was not found. Run chunk.ipynb first to load your book into the database, then restart the server.")
        raise SystemExit(2)
    except psycopg.errors.InsufficientPrivilege:
        _die("Checking database", "The database user has insufficient privileges. Use a DATABASE_URL with read access to book_chunks.")
        raise SystemExit(2)

    if count == 0:
        _die("Checking database", "The book_chunks table is empty. Run chunk.ipynb first to load your book into the database, then restart the server.")
        raise SystemExit(2)
    if embedded == 0:
        _die("Checking database", "No chunks in book_chunks have embeddings. Run chunk.ipynb again with the embedding step enabled, then restart the server.")
        raise SystemExit(2)

    try:
        from sentence_transformers import SentenceTransformer  # noqa: F401
    except ModuleNotFoundError:
        _die("Loading embedding model", "Python dependency is missing: sentence-transformers. Install it with: uv pip install sentence-transformers")
        raise SystemExit(2)

    _preflight_neo4j()

    print(f"= database ok: {count} chunks ({embedded} embedded)", flush=True)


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

    from knowledge_graph.graph import neo4j_store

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

def build_graph(pdf_path: Path, csv_path: Path, kind: str, course_name: str) -> None:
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
    sys.path.insert(0, str(project_root / "src" / "data"))
    sys.path.insert(0, str(package_src))

    _preflight()

    from knowledge_graph.graph import syllabus_extract
    from knowledge_graph.llm import client as llm_client

    # Event logging appends to the events table; this job only reads chunks, so
    # silence it (same seam the test suite uses).
    llm_client.log_event = lambda **_kwargs: 0

    workdir = csv_path.parent / f"{csv_path.stem}_work"
    workdir.mkdir(parents=True, exist_ok=True)
    course_file = workdir / "course.md"
    # Redirect the syllabus LLM cache too (module global, read at call time):
    # without this every upload writes cache files into the repo's courses/cache/.
    syllabus_extract.CACHE_DIR = workdir / "llm_cache" / "syllabus_extract"
    _stage("Extracting course outline")
    syllabus_extract.extract_syllabus(pdf_path, kind, course_name, out_path=course_file)

    from knowledge_graph.graph import (
        atom_meta,
        cross_branch,
        decompose,
        freeze,
        prereqs,
        review,
        validate,
    )
    from knowledge_graph.db import vector_search

    # One embedding model instance shared by every stage in this process.
    # Eager: a missing model download fails here, not midway through the graph.
    print("= loading embedding model (first run downloads ~1.3 GB)", flush=True)
    _stage("Loading embedding model")
    vector_search._model = vector_search._get_model()

    checkpoints = workdir / "checkpoints"
    cache = workdir / "llm_cache"
    tree_path = checkpoints / "tree.json"
    atoms_path = checkpoints / "atoms.json"
    edges_path = checkpoints / "edges.json"
    cross_path = checkpoints / "cross_edges.json"
    final_edges_path = checkpoints / "final_edges.json"

    # Per-request isolation: every stage's run() takes explicit checkpoint paths
    # (tree, edges, atoms, cross edges, final edges, report), so nothing is written
    # into the repository's own committed checkpoints. What still needs patching
    # are the values the stages read as module globals: the course file and the
    # LLM cache directories (a temp dir per request).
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
        from knowledge_graph.db.session import SessionLocal
        from knowledge_graph.db.models import BookChunk
        db = SessionLocal()
        try:
            rows = (
                db.query(BookChunk)
                .order_by(BookChunk.embedding.cosine_distance(qvec))
                .limit(k)
                .all()
            )
            return [{"chunk_id": c.chunk_id, "page": c.page_number, "text": c.content} for c in rows]
        finally:
            db.close()

    decompose.fetch_chunks = db_fetch
    atom_meta.fetch_chunks = db_fetch

    _stage("Creating learning graph")
    decompose.run(resume=False, tree_path=tree_path)
    _stage("Finding prerequisites")
    prereqs.run(tree_path=tree_path, edges_path=edges_path)
    _stage("Adding topic details")
    atom_meta.run(
        fetch=lambda query: db_fetch(query),
        tree_path=tree_path,
        atoms_path=atoms_path,
    )
    _stage("Connecting related topics")
    cross_branch.run(
        embed_fn=vector_search.embed,
        atoms_path=atoms_path,
        edges_path=cross_path,
    )
    _stage("Checking graph")
    validate.run(
        embed_fn=vector_search.embed,
        tree_path=tree_path,
        atoms_path=atoms_path,
        local_path=edges_path,
        cross_path=cross_path,
        final_path=final_edges_path,
        report_path=checkpoints / "validation_report.json",
    )

    atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
    edges = json.loads(final_edges_path.read_text(encoding="utf-8"))

    # The generated knowledge graph is stored in Neo4j, not in the PostgreSQL
    # database: one frozen (:GraphVersion) per upload, with (:Topic), (:Atom)
    # and [:PREREQUISITE_OF] edges. Stable node ids come from the freeze
    # identity (objective + provenance hash), so re-uploads stay comparable.
    _stage("Storing graph in Neo4j")
    from knowledge_graph.graph import neo4j_store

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
            course=course_name, kind=kind,
        )
    print(f"= stored in Neo4j: graph version {version} "
          f"({published['n_nodes']} atoms, {published['n_edges']} edges, "
          f"{published['n_topics']} topics)", flush=True)

    _stage("Writing CSV")
    review.export_nodes_csv(atoms, edges, csv_path)


_CURRENT_STAGE = "Starting graph processor"


def _stage(value: str) -> None:
    global _CURRENT_STAGE
    _CURRENT_STAGE = value


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a graph CSV from an uploaded PDF")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kind", required=True, choices=("textbook", "lecture_notes"))
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    try:
        build_graph(args.source, args.output, args.kind, args.name)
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
        elif "OPENROUTER_API_KEY" in str(exc):
            message = "The server is missing its OPENROUTER_API_KEY configuration."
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
