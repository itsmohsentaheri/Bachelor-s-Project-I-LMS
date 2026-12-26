"""Context-aware, hybrid source retrieval for atom metadata.

The metadata stage used to search the chunk store with the atom *title* only,
discarding the decomposition summary (which often carries the actual formulas
and terminology) and any chunks the decomposition stage had already found.
This module builds a richer query and combines:

* semantic (embedding) similarity,
* lexical overlap with the atom's concept terms,
* decomposition context chunks,
* neighbouring-chunk expansion (content that crosses a chunk boundary).
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Mapping

from knowledge_graph.sources.atom_sources import atom_query_terms, score_passage
from knowledge_graph.text import normalize_text


_CHUNK_RE = re.compile(r"_p(\d+)_c(\d+)$")


def build_atom_query(atom: Mapping[str, Any]) -> str:
    """Combine every available piece of atom context into one retrieval query."""
    parts: list[str] = []
    for key in ("title", "summary", "learning_objective"):
        value = str(atom.get(key) or "").strip()
        if value:
            parts.append(value)
    for key in ("concept_terms", "formulas"):
        values = atom.get(key) or []
        if isinstance(values, str):
            values = [values]
        parts.extend(str(value).strip() for value in values if str(value).strip())
    # De-duplicate while preserving order.
    seen: set[str] = set()
    ordered: list[str] = []
    for part in parts:
        if part not in seen:
            seen.add(part)
            ordered.append(part)
    return " ".join(ordered) or str(atom.get("title") or "")


def _lexical_score(terms: Mapping[str, float], chunk: Mapping[str, Any]) -> float:
    text = str(chunk.get("text") if chunk.get("text") is not None else chunk.get("content") or "")
    if not terms:
        return 0.0
    idf = {term: 1.0 for term in terms}
    return score_passage(terms, idf, text)["score"]


def lexical_rank(chunks: Iterable[Mapping[str, Any]], terms: Mapping[str, float],
                 limit: int) -> list[dict[str, Any]]:
    scored: list[tuple[float, dict[str, Any]]] = []
    for chunk in chunks:
        score = _lexical_score(terms, chunk)
        if score > 0:
            scored.append((score, dict(chunk)))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _, chunk in scored[: max(1, int(limit))]]


def _chunk_position(chunk_id: str) -> tuple[int, int] | None:
    match = _CHUNK_RE.search(chunk_id or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _neighbors(all_chunks: Iterable[Mapping[str, Any]], chunk_id: str) -> list[dict[str, Any]]:
    position = _chunk_position(chunk_id)
    if position is None:
        return []
    page, number = position
    found: list[dict[str, Any]] = []
    for chunk in all_chunks:
        other = _chunk_position(str(chunk.get("chunk_id") or ""))
        if other is None:
            continue
        other_page, other_number = other
        if other_page == page and abs(other_number - number) == 1:
            found.append(dict(chunk))
    return found


def hybrid_retrieve(
    atom: Mapping[str, Any],
    *,
    search: Callable[[str, int], list[dict[str, Any]]] | None = None,
    all_chunks: Iterable[Mapping[str, Any]] | None = None,
    fetch_by_ids: Callable[[list[str]], list[dict[str, Any]]] | None = None,
    k: int = 8,
    expand_neighbors: bool = True,
) -> list[dict[str, Any]]:
    """Return ranked candidate chunks for ``atom`` using hybrid retrieval.

    ``search(query, k)`` is the semantic retriever, ``all_chunks`` enables
    lexical ranking + neighbour expansion, and ``fetch_by_ids`` pulls the
    decomposition context chunks the atom inherited.
    """
    limit = max(1, int(k))
    terms = atom_query_terms(atom)
    query = build_atom_query(atom)
    all_chunk_list = [dict(chunk) for chunk in (all_chunks or [])]

    pool: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}

    def add(chunk: Mapping[str, Any], bonus: float) -> None:
        chunk_id = str(chunk.get("chunk_id") or "")
        if not chunk_id:
            return
        if chunk_id not in pool:
            pool[chunk_id] = dict(chunk)
            scores[chunk_id] = 0.0
        scores[chunk_id] += bonus

    if search is not None:
        try:
            semantic = search(query, limit) or []
        except Exception:
            semantic = []
        for rank, chunk in enumerate(semantic):
            add(chunk, 1.0 / (rank + 1))

    if fetch_by_ids is not None:
        context_ids = [str(cid) for cid in (atom.get("context_chunk_ids") or []) if cid]
        if context_ids:
            try:
                for chunk in fetch_by_ids(context_ids) or []:
                    add(chunk, 1.5)
            except Exception:
                pass

    if all_chunk_list:
        for chunk in lexical_rank(all_chunk_list, terms, limit):
            add(chunk, 2.0 * _lexical_score(terms, chunk))

    # Always blend lexical evidence onto every candidate in the pool so a
    # semantic-only hit that shares no concept terms is down-ranked.
    for chunk_id, chunk in pool.items():
        scores[chunk_id] += _lexical_score(terms, chunk)

    if expand_neighbors and all_chunk_list:
        top_ids = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:limit]
        for chunk_id in top_ids:
            for neighbor in _neighbors(all_chunk_list, chunk_id):
                neighbor_id = str(neighbor.get("chunk_id") or "")
                if neighbor_id and neighbor_id not in pool:
                    add(neighbor, 0.5 + _lexical_score(terms, neighbor))

    ordered = sorted(scores, key=lambda cid: scores[cid], reverse=True)
    # Neighbour expansion is only useful if the neighbours are actually returned
    # as candidates, so allow a small extra budget for them.
    cap = limit + 4 if expand_neighbors else limit
    return [pool[chunk_id] for chunk_id in ordered[:cap]]
