"""CSV-backed storage for uploaded PDF chunks.

Chunks used to live in PostgreSQL/pgvector. They now live in one CSV file per
document, keyed by the document id (the SHA-256 of the uploaded file):

    <project>/.chunk_store/<document_id>.csv

The directory can be overridden with ``CHUNK_STORE_DIR``. Each row stores the
chunk metadata plus its embedding. Embeddings are base64-encoded float32
arrays, which keeps the file compact while matching pgvector's float4
precision. Reads are cached in memory and invalidated when the file changes.

This module deliberately has no database imports: the chunk store must work
offline and without ``DATABASE_URL``.
"""
from __future__ import annotations

import array
import base64
import csv
import json
import math
import os
import re
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterator

try:  # numpy is a project dependency; keep a pure-Python fallback for safety.
    import numpy as _np
except ModuleNotFoundError:  # pragma: no cover - exercised only without numpy
    _np = None


FIELDS = [
    "chunk_id",
    "source_id",
    "source_title",
    "page_number",
    "page_index",
    "printed_page_number",
    "content",
    "token_count",
    "embedding",
    "provenance",
    "extraction_metadata",
]

_SOURCE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")
_CACHE_LOCK = threading.RLock()
_CACHE: "OrderedDict[Path, tuple[int, int, list[dict[str, Any]]]]" = OrderedDict()
_CACHE_MAX_DOCUMENTS = 8


class ChunkStoreError(RuntimeError):
    """Raised when a chunk file cannot be read or written."""


def store_dir() -> Path:
    """Return the directory that holds the per-document chunk CSVs."""
    override = (os.environ.get("CHUNK_STORE_DIR") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    root = (os.environ.get("BACHELOR_PROJECT_DIR") or "").strip()
    if root:
        return (Path(root).expanduser().resolve() / ".chunk_store")
    return Path(__file__).resolve().parents[5] / ".chunk_store"


def chunk_path(source_id: str) -> Path:
    """Return the CSV path for ``source_id`` after validating the id."""
    if not isinstance(source_id, str) or not _SOURCE_ID_RE.fullmatch(source_id):
        raise ValueError("A chunk source id must be 1-80 letters, digits, '_' or '-'.")
    return store_dir() / f"{source_id}.csv"


def archive_dir() -> Path:
    """Durable archive for chunks removed from the active store.

    Defaults to ``<store_dir>/archive`` (overridable with ``CHUNK_ARCHIVE_DIR``).
    Reads fall back to this directory so a cleaned-up document can still be
    regenerated or inspected.
    """
    override = (os.environ.get("CHUNK_ARCHIVE_DIR") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return store_dir() / "archive"


def archive_path(source_id: str) -> Path:
    if not isinstance(source_id, str) or not _SOURCE_ID_RE.fullmatch(source_id):
        raise ValueError("A chunk source id must be 1-80 letters, digits, '_' or '-'.")
    return archive_dir() / f"{source_id}.csv"


def _document_dirs() -> list[Path]:
    return [directory for directory in (store_dir(), archive_dir()) if directory.is_dir()]


def _encode_embedding(vector: Any) -> str:
    if vector is None:
        return ""
    values = [float(value) for value in vector]
    if not values:
        return ""
    return base64.b64encode(array.array("f", values).tobytes()).decode("ascii")


def _decode_embedding(text: str) -> list[float] | None:
    text = (text or "").strip()
    if not text:
        return None
    if text.startswith("["):
        # Tolerate a JSON list, e.g. a hand-written or migrated row.
        return [float(value) for value in json.loads(text)]
    raw = base64.b64decode(text.encode("ascii"), validate=True)
    if len(raw) % 4:
        raise ChunkStoreError("A stored embedding has an invalid byte length.")
    values = array.array("f")
    values.frombytes(raw)
    return values.tolist()


def _as_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _decode_extraction(value: Any) -> dict[str, Any] | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalize_record(record: dict[str, Any], source_id: str, source_title: str | None) -> dict[str, Any]:
    chunk_id = str(record.get("chunk_id") or "").strip()
    if not chunk_id:
        raise ValueError("Every chunk needs a chunk_id.")
    content = record.get("content")
    if content is None:
        content = ""
    return {
        "chunk_id": chunk_id[:100],
        "source_id": source_id,
        "source_title": (source_title if source_title is not None else record.get("source_title")) or "",
        "page_number": _as_int(record.get("page_number")),
        "page_index": _as_int(record.get("page_index")),
        "printed_page_number": _as_int(record.get("printed_page_number")),
        "content": str(content),
        "token_count": _as_int(record.get("token_count"), 0) or 0,
        "embedding": record.get("embedding"),
        "provenance": _provenance(record.get("provenance"), chunk_id, source_id),
        "extraction_metadata": record.get("extraction_metadata"),
    }


def _provenance(value: Any, chunk_id: str, source_id: str) -> str:
    if re.fullmatch(re.escape(source_id[:16]) + r"_graph_\d+", chunk_id):
        return "graph_metadata"
    if value in ("document", "graph_metadata"):
        return value
    if not value and re.fullmatch(re.escape(source_id[:16]) + r"_p\d+_c\d+", chunk_id):
        return "document"
    return "unknown"


class ChunkWriter:
    """Stream chunks to a temporary CSV and atomically publish it on success."""

    def __init__(self, source_id: str, source_title: str | None = None):
        self.source_id = source_id
        self.source_title = source_title
        self.path = chunk_path(source_id)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, self._temp_name = tempfile.mkstemp(
            dir=self.path.parent, prefix=f".{source_id}.", suffix=".tmp"
        )
        self._handle = os.fdopen(handle, "w", encoding="utf-8", newline="")
        self._writer = csv.DictWriter(self._handle, fieldnames=FIELDS)
        self._writer.writeheader()
        self._closed = False
        self.count = 0

    def add(self, record: dict[str, Any]) -> None:
        if self._closed:
            raise ChunkStoreError("This chunk writer is already closed.")
        normalized = _normalize_record(record, self.source_id, self.source_title)
        extraction = normalized["extraction_metadata"]
        self._writer.writerow({
            "chunk_id": normalized["chunk_id"],
            "source_id": normalized["source_id"],
            "source_title": normalized["source_title"],
            "page_number": normalized["page_number"] if normalized["page_number"] is not None else "",
            "page_index": normalized["page_index"] if normalized["page_index"] is not None else "",
            "printed_page_number": (
                normalized["printed_page_number"] if normalized["printed_page_number"] is not None else ""
            ),
            "content": normalized["content"],
            "token_count": normalized["token_count"],
            "embedding": _encode_embedding(normalized["embedding"]),
            "provenance": normalized["provenance"],
            "extraction_metadata": (
                json.dumps(extraction, ensure_ascii=False) if isinstance(extraction, dict) else ""
            ),
        })
        self.count += 1

    def commit(self) -> int:
        if not self._closed:
            self._handle.flush()
            os.fsync(self._handle.fileno())
            self._handle.close()
            os.replace(self._temp_name, self.path)
            self._closed = True
            _invalidate(self.path)
        return self.count

    def abort(self) -> None:
        if not self._closed:
            self._handle.close()
            try:
                os.unlink(self._temp_name)
            except FileNotFoundError:
                pass
            self._closed = True

    def __enter__(self) -> "ChunkWriter":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if exc_type is None:
            self.commit()
        else:
            self.abort()


def save_chunks(source_id: str, chunks: list[dict[str, Any]],
                *, source_title: str | None = None) -> int:
    """Replace ``source_id``'s chunk CSV with ``chunks`` and return the count."""
    with ChunkWriter(source_id, source_title) as writer:
        for chunk in chunks:
            writer.add(chunk)
    return writer.count


def _invalidate(path: Path) -> None:
    with _CACHE_LOCK:
        _CACHE.pop(path, None)


def clear_cache() -> None:
    """Drop every cached document (used by tests and long-running servers)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def has_stored_chunks(source_id: str) -> bool:
    """True when ``source_id`` has stored chunks that all carry embeddings.

    Chunk files are written atomically (temp file + replace), so an existing
    file is a complete write. Re-uploading the same PDF maps to the same
    ``source_id``; when this returns True the caller can skip re-chunking and
    re-embedding the document entirely.
    """
    try:
        rows = load_chunks(source_id)
    except ChunkStoreError:
        return False
    return bool(rows) and all(row.get("embedding") for row in rows)


def load_chunks(source_id: str) -> list[dict[str, Any]]:
    """Return every chunk for ``source_id`` in file order.

    A missing file is not an error; it simply means the document has no stored
    chunks. The parsed rows are cached until the file's mtime or size changes.
    """
    path = chunk_path(source_id)
    if not path.exists():
        archived = archive_path(source_id)
        if archived.exists():
            path = archived
    try:
        stat = path.stat()
    except FileNotFoundError:
        return []
    key = (stat.st_mtime_ns, stat.st_size)
    with _CACHE_LOCK:
        cached = _CACHE.get(path)
        if cached is not None and cached[0] == key[0] and cached[1] == key[1]:
            _CACHE.move_to_end(path)
            return [dict(row) for row in cached[2]]

    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for raw in csv.DictReader(handle):
                provenance = _provenance(raw.get("provenance"), (raw.get("chunk_id") or "").strip(), source_id)
                has_page = provenance != "graph_metadata"
                rows.append({
                    "chunk_id": (raw.get("chunk_id") or "").strip(),
                    "source_id": (raw.get("source_id") or source_id).strip(),
                    "source_title": (raw.get("source_title") or "").strip(),
                    "page_number": _as_int(raw.get("page_number")) if has_page else None,
                    "page_index": _as_int(raw.get("page_index")) if has_page else None,
                    "printed_page_number": _as_int(raw.get("printed_page_number")) if has_page else None,
                    "content": raw.get("content") or "",
                    "token_count": _as_int(raw.get("token_count"), 0) or 0,
                    "embedding": _decode_embedding(raw.get("embedding") or ""),
                    "provenance": provenance,
                    "extraction_metadata": _decode_extraction(raw.get("extraction_metadata")),
                })
    except (OSError, csv.Error, ValueError) as exc:
        raise ChunkStoreError(f"Could not read chunks for {source_id}: {exc}") from exc

    with _CACHE_LOCK:
        _CACHE[path] = (key[0], key[1], rows)
        _CACHE.move_to_end(path)
        while len(_CACHE) > _CACHE_MAX_DOCUMENTS:
            _CACHE.popitem(last=False)
    return [dict(row) for row in rows]


def has_document(source_id: str) -> bool:
    return bool(load_chunks(source_id))


def document_title(source_id: str) -> str | None:
    for row in load_chunks(source_id):
        title = (row.get("source_title") or "").strip()
        if title:
            return title
    return None


def fetch(source_id: str, chunk_ids: list[str]) -> list[dict[str, Any]]:
    """Return chunks matching ``chunk_ids`` in the requested order."""
    by_id = {row["chunk_id"]: row for row in load_chunks(source_id)}
    return [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]


def document_text(source_id: str) -> tuple[str, str]:
    """Return the full document text with page labels plus its title."""
    rows = [row for row in load_chunks(source_id) if row.get("provenance") == "document" and row.get("page_number")]
    if not rows:
        return "", "Uploaded document"
    text = "\n\n".join(
        f"[Page {row.get('page_number') or '?'}]\n{row.get('content') or ''}" for row in rows
    )
    return text, (document_title(source_id) or "Uploaded document")


def all_chunk_ids(source_id: str | None = None) -> set[str]:
    """Return chunk ids for one document, or across every stored document."""
    if source_id is not None:
        return {row["chunk_id"] for row in load_chunks(source_id)}
    ids: set[str] = set()
    for directory in _document_dirs():
        for path in directory.glob("*.csv"):
            try:
                ids.update(row["chunk_id"] for row in load_chunks(path.stem))
            except ChunkStoreError:
                continue
    return ids


def _cosine_scores(rows: list[dict[str, Any]], vector: list[float]) -> list[float]:
    if _np is not None:
        matrix = _np.asarray([row["embedding"] for row in rows], dtype=_np.float32)
        query = _np.asarray(vector, dtype=_np.float32)
        if matrix.ndim != 2 or matrix.shape[1] != query.shape[0]:
            raise ValueError("Stored embeddings do not match the query dimension.")
        matrix_norms = _np.linalg.norm(matrix, axis=1)
        query_norm = float(_np.linalg.norm(query))
        denom = _np.where(matrix_norms == 0, 1.0, matrix_norms) * (query_norm or 1.0)
        return [float(score) for score in (matrix @ query) / denom]

    scores: list[float] = []
    query_norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    for row in rows:
        embedding = row["embedding"]
        if len(embedding) != len(vector):
            raise ValueError("Stored embeddings do not match the query dimension.")
        dot = sum(a * b for a, b in zip(embedding, vector))
        norm = math.sqrt(sum(value * value for value in embedding)) or 1.0
        scores.append(dot / (norm * query_norm))
    return scores


def _rank(rows: list[dict[str, Any]], vector: list[float], limit: int) -> list[dict[str, Any]]:
    candidates = [row for row in rows if row.get("embedding")]
    if not candidates:
        return []
    scores = _cosine_scores(candidates, vector)
    order = sorted(range(len(candidates)), key=lambda index: scores[index], reverse=True)
    return [candidates[index] for index in order[:max(1, int(limit))]]


def search(source_id: str, vector: list[float], limit: int = 5) -> list[dict[str, Any]]:
    """Cosine-rank one document's chunks against ``vector``."""
    if not isinstance(vector, list) or not vector:
        raise ValueError("A non-empty query embedding is required.")
    return _rank(load_chunks(source_id), vector, limit)


def search_all(vector: list[float], limit: int = 5, source_id: str | None = None) -> list[dict[str, Any]]:
    """Cosine-rank chunks across every stored document (or just one)."""
    if source_id is not None:
        return search(source_id, vector, limit)
    if not isinstance(vector, list) or not vector:
        raise ValueError("A non-empty query embedding is required.")
    rows: list[dict[str, Any]] = []
    for directory in _document_dirs():
        for path in directory.glob("*.csv"):
            try:
                rows.extend(load_chunks(path.stem))
            except ChunkStoreError:
                continue
    return _rank(rows, vector, limit)


def export_database_to_csv(database_url: str | None = None) -> dict[str, int]:
    """One-time migration: copy ``book_chunks`` rows from PostgreSQL to CSV.

    Kept as an explicit helper so normal reads never touch PostgreSQL. Returns
    ``{source_id: chunk_count}`` for the documents that were written.
    """
    import psycopg

    url = (database_url or os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set; cannot migrate chunks from PostgreSQL.")
    with psycopg.connect(url, connect_timeout=10) as connection:
        rows = connection.execute(
            "SELECT chunk_id, source_id, source_title, page_number, content, token_count, "
            "embedding::text FROM book_chunks ORDER BY id"
        ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = {}
    for chunk_id, source_id, source_title, page_number, content, token_count, embedding in rows:
        if not source_id:
            continue
        grouped.setdefault(source_id, []).append({
            "chunk_id": chunk_id,
            "source_title": source_title,
            "page_number": page_number,
            "content": content,
            "token_count": token_count,
            "embedding": json.loads(embedding) if embedding else None,
        })

    written: dict[str, int] = {}
    for source_id, chunks in grouped.items():
        title = next((chunk.get("source_title") for chunk in chunks if chunk.get("source_title")), None)
        written[source_id] = save_chunks(source_id, chunks, source_title=title)
    return written


def _iter_store_documents() -> Iterator[tuple[str, int]]:
    seen: set[str] = set()
    for directory in _document_dirs():
        for path in sorted(directory.glob("*.csv")):
            if path.stem in seen:
                continue
            seen.add(path.stem)
            yield path.stem, len(load_chunks(path.stem))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Inspect or migrate the CSV chunk store.")
    parser.add_argument("--dir", action="store_true", help="show the chunk store directory")
    parser.add_argument("--list", action="store_true", help="list stored documents and chunk counts")
    parser.add_argument("--migrate-from-db", action="store_true",
                        help="copy book_chunks rows from PostgreSQL into CSV files")
    args = parser.parse_args()
    if args.migrate_from_db:
        print(json.dumps(export_database_to_csv(), indent=2))
    elif args.list:
        print(json.dumps(dict(_iter_store_documents()), indent=2))
    else:
        print(store_dir())
