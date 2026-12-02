"""The one storage preflight shared by the web app's two entry points.

check_database.py (the /api/database-status probe) and process_graph.py (the
upload pipeline) must both fail fast, with a specific reason, before any LLM
call is spent. The two stores they depend on:

1. the pgvector chunk database (``DATABASE_URL``) — the retrieval source the
   graph is built from;
2. the Neo4j server (``NEO4J_*``) — where the generated knowledge graph is
   stored.

The probe logic lives here so the two callers can never drift apart. Every
failure raises :class:`StorageError` with a plain, user-facing reason; each
caller turns it into its own output format (``DB_ERROR:`` for the status
probe, a structured ``GRAPH_ERROR:`` for the pipeline).
"""
from __future__ import annotations

import os


class StorageError(Exception):
    """A storage probe failed; ``str(exc)`` is a user-facing reason."""


def _short(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


def _load_env() -> None:
    """Load the project's .env (when present) so a DATABASE_URL that lives only
    in the file is still seen. The callers run with cwd = project root."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ModuleNotFoundError:
        pass


def database_url() -> str:
    """DATABASE_URL, or a specific error when missing or not PostgreSQL-shaped."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        _load_env()
        url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise StorageError(
            "DATABASE_URL is not set. The graph is built from the chunks in your "
            "database — set DATABASE_URL to the pgvector database URL (the one "
            "chunk.ipynb filled) and restart the server."
        )
    if not url.startswith(("postgresql://", "postgres://")):
        raise StorageError(
            "DATABASE_URL does not look like a PostgreSQL URL. The graph pipeline "
            "needs the pgvector database that chunk.ipynb populated."
        )
    return url


def chunk_store_status() -> tuple[int, int]:
    """Return ``(chunks, embedded chunks)`` in book_chunks, or raise StorageError."""
    url = database_url()

    try:
        import psycopg
    except ModuleNotFoundError:
        raise StorageError(
            "Python dependency is missing: psycopg. Install the project "
            "dependencies with uv sync."
        )

    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            count = conn.execute("SELECT COUNT(*) FROM book_chunks").fetchone()[0]
            embedded = conn.execute(
                "SELECT COUNT(*) FROM book_chunks WHERE embedding IS NOT NULL"
            ).fetchone()[0]
    except psycopg.OperationalError as exc:
        raise StorageError(
            f"Could not connect to the database: {_short(exc)} Check DATABASE_URL "
            "and that the database is reachable."
        )
    except psycopg.errors.UndefinedTable:
        raise StorageError(
            "The book_chunks table was not found. Run chunk.ipynb first to load "
            "your book into the database, then restart the server."
        )
    except psycopg.errors.InsufficientPrivilege:
        raise StorageError(
            "The database user has insufficient privileges. Use a DATABASE_URL "
            "with read access to book_chunks."
        )

    if count == 0:
        raise StorageError(
            "The book_chunks table is empty. Run chunk.ipynb first to load your "
            "book into the database, then restart the server."
        )
    if embedded == 0:
        raise StorageError(
            "No chunks in book_chunks have embeddings. Run chunk.ipynb again with "
            "the embedding step enabled, then restart the server."
        )
    return count, embedded


def graph_store_status() -> dict:
    """Reach the Neo4j graph store and return its stats, or raise StorageError.

    The generated knowledge graph is stored in Neo4j, so the server must be
    reachable up front — a bad NEO4J_URI is caught before any LLM call is
    spent, with the variables to set named in the error.
    """
    try:
        import neo4j  # noqa: F401
    except ModuleNotFoundError:
        raise StorageError(
            "Python dependency is missing: neo4j. Install the project "
            "dependencies with uv sync."
        )

    try:
        from bachelor_s_project_i_lms.graph import neo4j_store
    except ModuleNotFoundError:
        raise StorageError(
            "The project package is not importable from this Python. Run the "
            "server with the project's virtualenv or set PYTHON to it."
        )

    try:
        with neo4j_store.open_session() as session:
            return neo4j_store.graph_stats(session)
    except neo4j_store.GraphStoreError as exc:
        raise StorageError(str(exc))
    except Exception as exc:  # driver-level errors (auth, protocol, ...)
        raise StorageError(f"Neo4j query failed: {_short(exc)}")
