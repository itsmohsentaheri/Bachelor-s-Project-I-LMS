"""Quick storage probe for the web app's /api/database-status endpoint.

Two stores are probed, both needed before an upload can be processed:

1. the pgvector chunk database (``DATABASE_URL``) — the retrieval source the
   graph is built from;
2. the Neo4j server (``NEO4J_*``) — where the generated knowledge graph is
   stored.

Prints nothing on success (exit 0); on failure prints ``DB_ERROR: <reason>``
and exits non-zero. The probe logic lives in storage_check.py, the single
module this probe shares with process_graph.py — but this entry point never
downloads the embedding model, a status check must stay instant.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # storage_check.py lives next to this file
import storage_check


def _fail(message: str) -> None:
    print(f"DB_ERROR:{message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def main() -> None:
    try:
        count, embedded = storage_check.chunk_store_status()
        stats = storage_check.graph_store_status()
    except storage_check.StorageError as exc:
        _fail(str(exc))

    print(f"ok: {count} chunks ({embedded} embedded), "
          f"neo4j {stats['atoms']} atoms / {stats['edges']} edges in {stats['versions']} versions")


if __name__ == "__main__":
    main()
