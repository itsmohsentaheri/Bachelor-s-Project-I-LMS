"""Quick PostgreSQL and Neo4j probe for the web app's /api/database-status endpoint.

Two stores are probed before an upload can be processed:

1. PostgreSQL (``DATABASE_URL``) — ordinary LMS data and saved chat files
   (uploaded PDF chunks themselves live in CSV files, not PostgreSQL);
2. the Neo4j server (``NEO4J_*``) — where the generated knowledge graph is
   stored.

Prints nothing on success (exit 0); on failure prints ``DB_ERROR: <reason>``
and exits non-zero. Shares the preflight logic with process_graph.py but never
downloads the embedding model — a status check must stay instant.
"""
import os
import sys


def _fail(message: str) -> None:
    print(f"DB_ERROR:{message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()
    from knowledge_graph.db import local_storage
    url = os.environ.get("DATABASE_URL", "").strip()
    if local_storage.enabled():
        try:
            with local_storage.connect() as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception as exc:
            _fail(f"Local database: {str(exc)[:160]}")
    elif not url:
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ModuleNotFoundError:
            pass
        url = os.environ.get("DATABASE_URL", "").strip()
    if not local_storage.enabled() and not url:
        _fail("DATABASE_URL is not set.")
    if not local_storage.enabled() and not url.startswith(("postgresql://", "postgres://")):
        _fail("DATABASE_URL is not a PostgreSQL URL.")

    try:
        import psycopg
    except ModuleNotFoundError:
        _fail("Python dependency is missing: psycopg.")
    if not local_storage.enabled():
        try:
            with psycopg.connect(url, connect_timeout=10) as conn:
                conn.execute("SELECT 1").fetchone()
        except psycopg.OperationalError as exc:
            first = str(exc).strip().splitlines()[0] if str(exc).strip() else "connection failed"
            _fail(f"Could not connect: {first[:160]}")
        except psycopg.errors.InsufficientPrivilege:
            _fail("The database user cannot access PostgreSQL.")

    # The generated knowledge graph is stored in Neo4j — probe it too, so a
    # missing server is reported here instead of failing a 20-minute upload.
    try:
        import neo4j  # noqa: F401
    except ModuleNotFoundError:
        _fail("Python dependency is missing: neo4j.")
    try:
        from knowledge_graph.stages.stage_08_review_publish import neo4j_store
    except ModuleNotFoundError:
        _fail("The project package is not importable from this Python. Run the server with the project's virtualenv or set PYTHON to it.")
    try:
        with neo4j_store.open_session() as session:
            session.run("RETURN 1 AS ready").single()
    except neo4j_store.GraphStoreError as exc:
        _fail(f"Neo4j: {str(exc)[:200]}")
    except Exception as exc:
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else "connection failed"
        _fail(f"Neo4j query failed: {first[:160]}")

    print("ok: application storage and Neo4j are reachable")


if __name__ == "__main__":
    main()
