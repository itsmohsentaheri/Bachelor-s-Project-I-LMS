import pytest

from knowledge_graph.sources import chunk_lifecycle, chunk_store
from knowledge_graph.sources.atom_sources import build_source_passages


DOC = "a" * 64


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path / "chunks"))
    monkeypatch.delenv("CHUNK_ARCHIVE_DIR", raising=False)
    monkeypatch.delenv("CHUNK_STORE_RETENTION", raising=False)
    chunk_store.clear_cache()
    chunk_store.save_chunks(DOC, [
        {"chunk_id": DOC[:16] + "_p85_c1", "page_number": 85,
         "content": "Mahalanobis distance formula", "provenance": "document"},
        {"chunk_id": DOC[:16] + "_p86_c1", "page_number": 86,
         "content": "Euclidean distance formula", "provenance": "document"},
    ])
    chunk_store.clear_cache()
    yield tmp_path
    chunk_store.clear_cache()


def atoms_with_snapshots():
    passages = build_source_passages([
        {"chunk_id": DOC[:16] + "_p85_c1", "page_number": 85,
         "content": "Mahalanobis distance formula", "provenance": "document"},
    ], DOC)
    return [{
        "temp_id": "a1",
        "title": "Mahalanobis distance",
        "source_chunk_ids": [DOC[:16] + "_p85_c1"],
        "source_passages": passages,
    }]


def test_cleanup_cannot_run_before_persistence(store):
    result = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1,
        persisted=False, policy="archive",
    )
    assert result["status"] == "skipped"
    assert "graph has not been persisted" in result["reasons"]
    assert chunk_store.chunk_path(DOC).exists()


def test_failed_generation_preserves_temporary_chunks(store):
    # A failed generation is modelled by persisted=False; nothing is removed.
    chunk_lifecycle.cleanup_chunks(DOC, atoms=atoms_with_snapshots(), persisted=False, policy="archive")
    assert chunk_store.chunk_path(DOC).exists()
    assert len(chunk_store.load_chunks(DOC)) == 2


def test_cleanup_refuses_when_snapshots_are_incomplete(store):
    atoms = [{"temp_id": "a1", "source_chunk_ids": [DOC[:16] + "_p85_c1"],
              "source_passages": []}]
    result = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms, graph_version=1, persisted=True, policy="archive",
    )
    assert result["status"] == "skipped"
    assert chunk_store.chunk_path(DOC).exists()


def test_cleanup_refuses_chunks_referenced_by_other_graph_versions(store):
    result = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=2, persisted=True,
        policy="archive", other_active_chunk_ids=[DOC[:16] + "_p85_c1"],
    )
    assert result["status"] == "skipped"
    assert result["active_overlap"] == [DOC[:16] + "_p85_c1"]
    assert chunk_store.chunk_path(DOC).exists()


def test_keep_policy_does_nothing(store):
    result = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="keep",
    )
    assert result["status"] == "skipped"
    assert chunk_store.chunk_path(DOC).exists()


def test_archive_cleanup_is_idempotent_and_regeneration_still_works(store):
    first = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="archive",
    )
    assert first["status"] == "archived"
    assert not chunk_store.chunk_path(DOC).exists()
    assert chunk_store.archive_path(DOC).exists()

    # Reads fall back to the durable archive, so regeneration remains possible.
    assert len(chunk_store.load_chunks(DOC)) == 2
    assert chunk_store.has_document(DOC)

    second = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="archive",
    )
    assert second["status"] == "already_clean"


def test_purge_requires_an_archive_copy(store):
    result = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="purge",
    )
    assert result["status"] == "skipped"
    assert chunk_store.chunk_path(DOC).exists()

    chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="archive",
    )
    # Recreate the active file, then purge it now that an archive exists.
    chunk_store.save_chunks(DOC, [{"chunk_id": DOC[:16] + "_p85_c1", "page_number": 85,
                                   "content": "Mahalanobis distance formula", "provenance": "document"}])
    purged = chunk_lifecycle.cleanup_chunks(
        DOC, atoms=atoms_with_snapshots(), graph_version=1, persisted=True, policy="purge",
    )
    assert purged["status"] == "purged"
    assert not chunk_store.chunk_path(DOC).exists()
    assert chunk_store.archive_path(DOC).exists()
