"""Unit tests for the CSV-backed chunk store (no database, no network)."""
import csv

import pytest

from knowledge_graph.sources import chunk_store


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path / "chunks"))
    chunk_store.clear_cache()
    yield tmp_path / "chunks"
    chunk_store.clear_cache()


def _chunk(chunk_id, page, content, embedding=None):
    return {
        "chunk_id": chunk_id,
        "page_number": page,
        "content": content,
        "token_count": len(content.split()),
        "embedding": embedding,
        "provenance": "document",
    }


def test_round_trip_preserves_fields(store):
    chunk_store.save_chunks("doc1", [
        _chunk("c1", 1, "first chunk", [0.1, 0.2, 0.3]),
        _chunk("c2", 2, "second chunk", [0.4, 0.5, 0.6]),
    ], source_title="My Book")

    rows = chunk_store.load_chunks("doc1")
    assert [row["chunk_id"] for row in rows] == ["c1", "c2"]
    assert rows[0]["source_title"] == "My Book"
    assert rows[0]["page_number"] == 1
    assert rows[0]["token_count"] == 2
    assert rows[1]["embedding"] == pytest.approx([0.4, 0.5, 0.6], abs=1e-6)


def test_csv_header_and_embedding_encoding(store):
    chunk_store.save_chunks("doc1", [_chunk("c1", 1, "text", [1.0, 0.0])])
    path = chunk_store.chunk_path("doc1")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        row = next(reader)
    assert reader.fieldnames == chunk_store.FIELDS
    assert row["embedding"] and row["embedding"] != "[1.0, 0.0]"
    assert chunk_store.load_chunks("doc1")[0]["embedding"] == pytest.approx([1.0, 0.0])


def test_missing_document_is_empty(store):
    assert chunk_store.load_chunks("missing") == []
    assert chunk_store.has_document("missing") is False
    assert chunk_store.document_title("missing") is None
    assert chunk_store.search("missing", [1.0, 0.0]) == []


def test_fetch_preserves_requested_order(store):
    chunk_store.save_chunks("doc1", [
        _chunk("c1", 1, "one", [1.0, 0.0]),
        _chunk("c2", 2, "two", [0.0, 1.0]),
        _chunk("c3", 3, "three", [0.5, 0.5]),
    ])
    rows = chunk_store.fetch("doc1", ["c3", "c1", "nope"])
    assert [row["chunk_id"] for row in rows] == ["c3", "c1"]


def test_search_ranks_by_cosine_and_skips_missing_embeddings(store):
    chunk_store.save_chunks("doc1", [
        _chunk("near", 1, "near", [1.0, 0.0]),
        _chunk("far", 2, "far", [0.0, 1.0]),
        _chunk("none", 3, "no embedding", None),
    ])
    rows = chunk_store.search("doc1", [1.0, 0.0], limit=5)
    assert [row["chunk_id"] for row in rows] == ["near", "far"]


def test_save_replaces_previous_file(store):
    chunk_store.save_chunks("doc1", [_chunk("c1", 1, "old", [1.0])])
    chunk_store.save_chunks("doc1", [_chunk("c2", 2, "new", [1.0])])
    assert [row["chunk_id"] for row in chunk_store.load_chunks("doc1")] == ["c2"]


def test_document_text_labels_pages(store):
    chunk_store.save_chunks("doc1", [
        _chunk("c1", 1, "alpha", [1.0]),
        _chunk("c2", 2, "beta", [1.0]),
    ], source_title="Book")
    text, title = chunk_store.document_text("doc1")
    assert title == "Book"
    assert text == "[Page 1]\nalpha\n\n[Page 2]\nbeta"


def test_all_chunk_ids_across_documents(store):
    chunk_store.save_chunks("doc1", [_chunk("c1", 1, "a", [1.0])])
    chunk_store.save_chunks("doc2", [_chunk("c2", 1, "b", [1.0])])
    assert chunk_store.all_chunk_ids("doc1") == {"c1"}
    assert chunk_store.all_chunk_ids() == {"c1", "c2"}


def test_search_all_across_documents(store):
    chunk_store.save_chunks("doc1", [_chunk("c1", 1, "a", [1.0, 0.0])])
    chunk_store.save_chunks("doc2", [_chunk("c2", 1, "b", [0.0, 1.0])])
    rows = chunk_store.search_all([0.0, 1.0], limit=1)
    assert [row["chunk_id"] for row in rows] == ["c2"]


def test_invalid_source_id_is_rejected(store):
    with pytest.raises(ValueError):
        chunk_store.save_chunks("../escape", [_chunk("c1", 1, "x", [1.0])])


def test_aborted_writer_leaves_no_file(store):
    with pytest.raises(RuntimeError):
        with chunk_store.ChunkWriter("doc1", "Book") as writer:
            writer.add(_chunk("c1", 1, "x", [1.0]))
            raise RuntimeError("boom")
    assert not chunk_store.chunk_path("doc1").exists()
