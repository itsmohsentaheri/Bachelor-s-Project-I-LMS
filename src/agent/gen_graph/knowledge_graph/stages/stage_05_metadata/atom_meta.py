"""Phase 4: metadata for every atomic node (learning objective, time, difficulty,
misconceptions, and self-contained source snapshots).

For each atom we retrieve candidate textbook chunks using the atom's full context
(title + decomposition summary + learning objective + concept terms + formulas),
make ONE ``call_llm(..., AtomMetadata)`` and attach the result to the node.

Provenance and relevance are checked separately in code:

* provenance — any ``chunk_id`` the model returns that was not among the retrieved
  chunks is rejected;
* relevance — the selected chunks must actually support the atom's objective
  (``atom_sources.assess_objective_support``: deterministic retrieval relevance
  plus an optional semantic per-component support check), otherwise the atom is
  retained but explicitly marked ``source_coverage = insufficient/unverified``.

The complete chunk text (not an 800-character excerpt) is copied into
``atom["source_passages"]`` so the atom is self-contained at runtime.

Raw LLM outputs are cached per (atom context, chunk set) so an interrupted run
never pays twice, and the enriched tree is checkpointed after every root.
"""
from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

from knowledge_graph.stages.stage_03_decomposition.decompose import (
    CHECKPOINT_PATH,
    _norm,
    fetch_chunks,
    iter_atoms,
    load_checkpoint,
    save_checkpoint,
)
from knowledge_graph.sources.atom_sources import (
    assess_objective_support,
    build_source_passages,
)
from knowledge_graph.stages.stage_05_metadata.source_retrieval import build_atom_query
from .atom_meta_prompts import ATOM_META_SYSTEM, build_atom_meta_messages
from knowledge_graph.llm.client import call_llm
from knowledge_graph.llm.schemas import AtomMetadata

from knowledge_graph.paths import ATOMS_PATH, CACHE_DIR, atomic_write_text


def _worker_count() -> int:
    try:
        return max(1, min(32, int(os.getenv("GRAPH_LLM_CONCURRENCY", "8"))))
    except ValueError:
        return 8


# ----------------------------- LLM + cache -----------------------------

def _cache_key(atom: dict, chunks: list[dict]) -> Path:
    """Cache key covers the atom context AND the retrieved chunk set: re-embedding,
    a changed summary, or a changed retrieval must not reuse a stale verdict."""
    chunk_ids = sorted(str(c["chunk_id"]) for c in chunks)
    context = "\x1e".join([
        _norm(atom.get("title") or ""),
        _norm(atom.get("summary") or ""),
        _norm(atom.get("learning_objective") or ""),
    ])
    h = hashlib.sha256("\x1f".join([context, *chunk_ids]).encode()).hexdigest()
    return CACHE_DIR / f"atommeta_{h}.json"


def _select_chunks(atom: dict, fetch, retrieve, fetch_by_ids,
                   query_vector: list[float] | None = None) -> list[dict]:
    if retrieve is not None:
        try:
            chunks = retrieve(atom, query_vector) or []
        except TypeError:
            # retrieve callables without the query_vector parameter still work.
            chunks = retrieve(atom) or []
    else:
        chunks = (fetch or fetch_chunks)(build_atom_query(atom)) or []
    if fetch_by_ids is not None:
        context_ids = [str(cid) for cid in (atom.get("context_chunk_ids") or []) if cid]
        if context_ids:
            try:
                chunks = [*(fetch_by_ids(context_ids) or []), *chunks]
            except Exception:
                pass
    seen: set[str] = set()
    unique: list[dict] = []
    for chunk in chunks:
        chunk_id = str(chunk.get("chunk_id") or "")
        if chunk_id and chunk_id in seen:
            continue
        if chunk_id:
            seen.add(chunk_id)
        unique.append(chunk)
    return unique


def _sort_by_document_order(chunks: list[dict]) -> list[dict]:
    def key(chunk: dict):
        page = chunk.get("page_number")
        if page is None:
            page = chunk.get("page")
        try:
            page_key = int(page)
        except (TypeError, ValueError):
            page_key = 1 << 30
        return (page_key, str(chunk.get("chunk_id") or ""))

    return sorted(chunks, key=key)


def atom_meta(atom: dict, generate=None, fetch=None, *, retrieve=None,
              fetch_by_ids=None, document_id: str | None = None,
              corpus_chunks: list[dict] | None = None,
              semantic_verifier=None,
              query_vector: list[float] | None = None) -> Optional[AtomMetadata]:
    """Metadata for one atom, cached. Returns None (and flags the atom) when the model
    cites no valid database chunk: metadata without provenance is worthless.

    ``query_vector`` is the atom's pre-embedded retrieval query (see ``run``):
    when the whole root's queries are embedded in one batch, per-atom retrieval
    skips its own embedding round-trip."""
    chunks = _select_chunks(atom, fetch, retrieve, fetch_by_ids, query_vector)
    key = _cache_key(atom, chunks)
    if key.exists():
        out = AtomMetadata.model_validate_json(key.read_text(encoding="utf-8"))
    else:
        messages = build_atom_meta_messages(atom, chunks)
        out = call_llm(messages=messages, response_model=AtomMetadata, system=ATOM_META_SYSTEM, generate=generate)
        # Atomic write: atoms are annotated from worker threads.
        atomic_write_text(key, out.model_dump_json(indent=2))

    # Provenance check in code: the model may only cite chunks we actually retrieved.
    valid_ids = {str(c["chunk_id"]) for c in chunks}
    out.source_chunk_ids = [cid for cid in out.source_chunk_ids if cid in valid_ids]
    if not out.source_chunk_ids:
        atom["needs_review"] = True
        return None

    atom["learning_objective"] = out.learning_objective
    atom["estimated_time_min"] = out.estimated_time_min
    atom["difficulty_weight"] = out.difficulty_weight
    atom["type"] = out.type
    atom["common_misconceptions"] = [m.model_dump() for m in out.common_misconceptions]

    by_id = {str(chunk["chunk_id"]): chunk for chunk in chunks}
    selected = [by_id[cid] for cid in out.source_chunk_ids if cid in by_id]
    selected = _sort_by_document_order(selected)
    passages = build_source_passages(selected, document_id)

    corpus_texts = None
    if corpus_chunks:
        corpus_texts = [str(chunk.get("text") or chunk.get("content") or "") for chunk in corpus_chunks]
    elif chunks:
        corpus_texts = [str(chunk.get("text") or chunk.get("content") or "") for chunk in chunks]

    verdict = assess_objective_support(
        atom, passages, corpus_texts=corpus_texts, semantic_verifier=semantic_verifier,
    )
    accepted_ids = set(verdict["accepted_chunk_ids"])
    accepted_passages = [p for p in passages if p["chunk_id"] in accepted_ids]

    atom["source_chunk_ids"] = [p["chunk_id"] for p in accepted_passages]
    atom["source_passages"] = accepted_passages
    atom["source_coverage"] = verdict["status"]
    atom["source_relevance"] = {
        key: verdict[key]
        for key in (
            "status", "deterministic_status", "semantic_status", "semantic_upgrade",
            "coverage", "theoretical_coverage", "accepted_chunk_ids", "rejected",
            "reasons", "components", "deterministic_components", "semantic",
            "support_method", "extraction_quality", "snapshot_version",
        )
    }
    atom["rejected_source_chunk_ids"] = [item["chunk_id"] for item in verdict["rejected"]]
    out.source_chunk_ids = atom["source_chunk_ids"]
    if verdict["status"] == "insufficient":
        atom["needs_review"] = True
    return out


# ----------------------------- checkpoint -----------------------------

def save_atoms(atoms: list[dict], path: Path = ATOMS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(atoms, ensure_ascii=False, indent=2), encoding="utf-8")


def load_atoms(path: Path = ATOMS_PATH) -> Optional[list[dict]]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


# ----------------------------- entry point -----------------------------

def run(generate=None, fetch=None, tree_path: Path = CHECKPOINT_PATH, atoms_path: Path = ATOMS_PATH,
        *, retrieve=None, fetch_by_ids=None, document_id: str | None = None,
        corpus_chunks: list[dict] | None = None, semantic_verifier=None,
        reannotate_missing_sources: bool = False,
        embed_queries=None, progress_callback=None) -> tuple[list[dict], int]:
    """Fill metadata for every atom in the checkpointed tree.

    Already-annotated atoms are skipped, results are checkpointed after every root, and
    every LLM call is cached — safe to interrupt and resume.

    ``embed_queries(atoms) -> {temp_id: vector}`` (optional) batch-embeds the
    pending atoms' retrieval queries once per root, so the per-atom retrieval
    runs without its own embedding round-trip. ``progress_callback(done,
    total, root_title)`` (optional) reports progress across the whole run.
    Returns (tree, n_flagged) where n_flagged counts atoms left for human review.
    """
    tree = load_checkpoint(tree_path)
    if tree is None:
        raise RuntimeError("no tree checkpoint found — run decompose first")

    pending_by_root: list[tuple[dict, list[dict], list[dict]]] = []
    for root in tree:
        root_atoms = list(iter_atoms([root]))
        pending = [
            atom for atom in root_atoms
            if not atom.get("learning_objective")
            or (reannotate_missing_sources and not atom.get("source_passages"))
        ]
        pending_by_root.append((root, root_atoms, pending))
    grand_total = sum(len(pending) for _, _, pending in pending_by_root)

    n_flagged = 0
    done_atoms: list[dict] = []
    completed = 0
    workers = _worker_count()
    for root, root_atoms, pending in pending_by_root:
        query_vectors: dict[str, list[float]] = {}
        if embed_queries is not None and len(pending) > 1:
            try:
                query_vectors = embed_queries(pending) or {}
            except Exception:
                query_vectors = {}  # fall back to per-atom embedding

        def annotate(atom: dict):
            return atom_meta(atom, generate=generate, fetch=fetch, retrieve=retrieve,
                             fetch_by_ids=fetch_by_ids, document_id=document_id,
                             corpus_chunks=corpus_chunks, semantic_verifier=semantic_verifier,
                             query_vector=query_vectors.get(atom["temp_id"]))

        def report_progress():
            nonlocal completed
            completed += 1
            if progress_callback:
                progress_callback(completed, grand_total, root["title"])

        results: list[Optional[AtomMetadata]] = []
        if workers == 1 or len(pending) < 2:
            for atom in pending:
                results.append(annotate(atom))
                report_progress()
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(annotate, atom) for atom in pending]
                for future in as_completed(futures):
                    results.append(future.result())
                    report_progress()
        n_flagged += sum(result is None for result in results)
        save_checkpoint(tree, tree_path)
        done_atoms.extend({k: a[k] for k in a if k != "children"} for a in root_atoms)
        save_atoms(done_atoms, atoms_path)
        print(f"= {root['title']}: {sum(1 for a in root_atoms if a.get('learning_objective'))}/{len(root_atoms)} atoms annotated")
    return tree, n_flagged


if __name__ == "__main__":
    run()
