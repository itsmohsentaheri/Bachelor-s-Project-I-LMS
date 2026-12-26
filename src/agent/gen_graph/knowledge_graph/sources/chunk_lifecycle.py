"""Safe lifecycle for the temporary CSV chunk store.

The chunk store is a *temporary* working store used while a graph is generated.
Once every atom carries a complete, validated source snapshot and the graph has
been persisted, the active CSV may be cleaned up — but never unconditionally:

* ``CHUNK_STORE_RETENTION=keep`` (default) leaves everything untouched;
* ``archive`` copies the CSV to a durable archive before removing the active
  file (reads fall back to the archive, so regeneration stays possible);
* ``purge`` removes the active file only when an archive copy already exists.

Cleanup is refused unless the graph was persisted, every referenced chunk is
embedded with a valid content hash, and no other active graph version still
references the chunks. It is idempotent.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping

from knowledge_graph.sources import chunk_store
from knowledge_graph.sources.atom_sources import validate_source_passages


RETENTION_POLICIES = ("keep", "archive", "purge")


def retention_policy() -> str:
    value = (os.environ.get("CHUNK_STORE_RETENTION") or "keep").strip().lower()
    return value if value in RETENTION_POLICIES else "keep"


def referenced_chunk_ids(atoms: Iterable[Mapping[str, Any]]) -> set[str]:
    ids: set[str] = set()
    for atom in atoms:
        for chunk_id in atom.get("source_chunk_ids") or []:
            ids.add(str(chunk_id))
        for passage in atom.get("source_passages") or []:
            if isinstance(passage, Mapping) and passage.get("chunk_id"):
                ids.add(str(passage["chunk_id"]))
    return ids


def embedded_chunk_ids(atoms: Iterable[Mapping[str, Any]]) -> set[str]:
    ids: set[str] = set()
    for atom in atoms:
        for passage in atom.get("source_passages") or []:
            if isinstance(passage, Mapping) and passage.get("chunk_id"):
                ids.add(str(passage["chunk_id"]))
    return ids


def verify_snapshots(atoms: Iterable[Mapping[str, Any]],
                     *, document_id: str | None = None) -> dict[str, Any]:
    """Every chunk referenced by an atom must be embedded with a valid snapshot."""
    errors: list[str] = []
    missing: list[str] = []
    for atom in atoms:
        label = atom.get("temp_id") or atom.get("node_id") or atom.get("title") or "<atom>"
        passages = atom.get("source_passages") or []
        refs = [str(chunk_id) for chunk_id in (atom.get("source_chunk_ids") or [])]
        if refs and not passages:
            missing.append(str(label))
            errors.append(f"{label}: source_chunk_ids present but no source_passages")
            continue
        if passages:
            report = validate_source_passages(passages, document_id=document_id)
            errors.extend(f"{label}: {error}" for error in report["errors"])
            passage_ids = {str(p.get("chunk_id")) for p in passages if isinstance(p, Mapping)}
            unembedded = [chunk_id for chunk_id in refs if chunk_id not in passage_ids]
            if unembedded:
                missing.append(str(label))
                errors.append(f"{label}: referenced chunks not embedded: {unembedded}")
    return {"ok": not errors, "errors": errors, "missing": missing}


def plan_cleanup(document_id: str, *, atoms: Iterable[Mapping[str, Any]],
                 graph_version: Any = None, persisted: bool = False,
                 policy: str | None = None,
                 other_active_chunk_ids: Iterable[str] | None = None) -> dict[str, Any]:
    policy = policy or retention_policy()
    atoms = list(atoms)
    snapshot_report = verify_snapshots(atoms, document_id=document_id)
    reasons: list[str] = []
    eligible = True

    if not persisted:
        eligible = False
        reasons.append("graph has not been persisted")
    if policy == "keep":
        eligible = False
        reasons.append("retention policy is keep")

    referenced = referenced_chunk_ids(atoms)
    embedded = embedded_chunk_ids(atoms)
    if not snapshot_report["ok"]:
        eligible = False
        reasons.append("source snapshots are incomplete or invalid")
    if referenced - embedded:
        eligible = False
        reasons.append("some referenced chunks are not embedded")

    active_overlap: set[str] = set()
    if other_active_chunk_ids:
        active_overlap = referenced & {str(chunk_id) for chunk_id in other_active_chunk_ids}
        if active_overlap:
            eligible = False
            reasons.append("chunks are still referenced by another active graph version")

    return {
        "document_id": document_id,
        "policy": policy,
        "eligible": eligible,
        "reasons": reasons,
        "graph_version": graph_version,
        "referenced_chunk_ids": sorted(referenced),
        "embedded_chunk_ids": sorted(embedded),
        "missing_embeddings": sorted(referenced - embedded),
        "snapshot_errors": snapshot_report["errors"],
        "active_overlap": sorted(active_overlap),
    }


def cleanup_chunks(document_id: str, *, atoms: Iterable[Mapping[str, Any]],
                   graph_version: Any = None, persisted: bool = False,
                   policy: str | None = None,
                   other_active_chunk_ids: Iterable[str] | None = None,
                   archive_dir: str | Path | None = None) -> dict[str, Any]:
    """Clean up ``document_id``'s active chunk CSV if (and only if) it is safe."""
    policy = policy or retention_policy()
    plan = plan_cleanup(
        document_id, atoms=atoms, graph_version=graph_version, persisted=persisted,
        policy=policy, other_active_chunk_ids=other_active_chunk_ids,
    )
    if not plan["eligible"]:
        return {"status": "skipped", **plan}

    active = chunk_store.chunk_path(document_id)
    target = (Path(archive_dir) / f"{document_id}.csv") if archive_dir else chunk_store.archive_path(document_id)
    if not active.exists():
        return {"status": "already_clean", "archived": target.exists(), **plan}

    if policy == "purge":
        if not target.exists():
            return {"status": "skipped", "reasons": [*plan["reasons"], "purge requires an archive copy"],
                    **{k: v for k, v in plan.items() if k != "reasons"}}
        active.unlink()
        chunk_store.clear_cache()
        return {"status": "purged", "archived_path": str(target), **plan}

    # archive: copy to a durable archive, then remove the active working copy
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.tmp")
    shutil.copy2(active, temp)
    os.replace(temp, target)
    active.unlink()
    chunk_store.clear_cache()
    return {"status": "archived", "archived_path": str(target), **plan}
