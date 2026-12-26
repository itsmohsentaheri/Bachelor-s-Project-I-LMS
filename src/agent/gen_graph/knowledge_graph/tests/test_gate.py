"""Offline gates for the CSV chunk store.

These used to require a live PostgreSQL + pgvector instance. Chunks now live in
CSV files, so the gates run everywhere: the store must be writable, chunks must
carry embeddings, and cosine search must return the nearest chunk.
"""
import pytest

from knowledge_graph.sources import chunk_store


def _chunks():
    return [
        {"chunk_id": "doc_p1_c1", "page_number": 1, "content": "alpha", "token_count": 1,
         "embedding": [1.0, 0.0, 0.0]},
        {"chunk_id": "doc_p1_c2", "page_number": 1, "content": "beta", "token_count": 1,
         "embedding": [0.0, 1.0, 0.0]},
        {"chunk_id": "doc_p2_c1", "page_number": 2, "content": "gamma", "token_count": 1,
         "embedding": [0.7, 0.7, 0.0]},
    ]


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path / "chunks"))
    chunk_store.clear_cache()
    yield tmp_path / "chunks"
    chunk_store.clear_cache()


def test_chunk_store_is_writable(store):
    chunk_store.store_dir().mkdir(parents=True, exist_ok=True)
    assert chunk_store.store_dir().is_dir()


def test_chunks_have_embeddings(store):
    chunk_store.save_chunks("doc", _chunks(), source_title="Book")
    rows = chunk_store.load_chunks("doc")
    assert len(rows) == 3
    assert all(row["embedding"] for row in rows)


def test_vector_search_returns_nearest_chunk(store):
    chunk_store.save_chunks("doc", _chunks(), source_title="Book")
    results = chunk_store.search("doc", [1.0, 0.0, 0.0], limit=2)
    assert [row["chunk_id"] for row in results] == ["doc_p1_c1", "doc_p2_c1"]


def test_document_title_is_stored(store):
    chunk_store.save_chunks("doc", _chunks(), source_title="Linear Algebra")
    assert chunk_store.document_title("doc") == "Linear Algebra"
