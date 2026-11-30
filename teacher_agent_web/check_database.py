"""Quick database probe for the web app's /api/database-status endpoint.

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
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ModuleNotFoundError:
            pass
        url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        _fail("DATABASE_URL is not set.")
    if not url.startswith(("postgresql://", "postgres://")):
        _fail("DATABASE_URL is not a PostgreSQL URL.")

    try:
        import psycopg
    except ModuleNotFoundError:
        _fail("Python dependency is missing: psycopg.")
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            count = conn.execute("SELECT COUNT(*) FROM book_chunks").fetchone()[0]
            embedded = conn.execute(
                "SELECT COUNT(*) FROM book_chunks WHERE embedding IS NOT NULL"
            ).fetchone()[0]
    except psycopg.OperationalError as exc:
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else "connection failed"
        _fail(f"Could not connect: {first[:160]}")
    except psycopg.errors.UndefinedTable:
        _fail("The book_chunks table was not found. Run chunk.ipynb first.")
    except psycopg.errors.InsufficientPrivilege:
        _fail("The database user has insufficient privileges.")

    if count == 0:
        _fail("The book_chunks table is empty. Run chunk.ipynb first.")
    if embedded == 0:
        _fail("No chunks have embeddings. Run chunk.ipynb with the embedding step enabled.")

    print(f"ok: {count} chunks ({embedded} embedded)")


if __name__ == "__main__":
    main()
