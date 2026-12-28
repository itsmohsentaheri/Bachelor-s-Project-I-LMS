from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from knowledge_graph.sources import chunk_store
from knowledge_graph.text import normalize_text
from .decompose_prompts import DECOMPOSE_SYSTEM, build_decompose_messages
from knowledge_graph.llm.client import call_llm
from knowledge_graph.llm.schemas import DecomposeOutput


MAX_DEPTH = 4
TOP_K_CHUNKS = 8
from knowledge_graph.paths import CACHE_DIR, COURSE_FILE, TREE_PATH as CHECKPOINT_PATH, atomic_write_text


def _worker_count() -> int:
    try:
        return max(1, min(32, int(os.getenv("GRAPH_LLM_CONCURRENCY", "8"))))
    except ValueError:
        return 8


def _norm(title: str) -> str:
    """Normalize a title for cache keys and dedup checks."""
    return normalize_text(title)


def _tid(*parts: str) -> str:
    """Short deterministic temp id (NOT the final node_id; that comes from freeze)."""
    return "t_" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:10]


# ----------------------------- step 1: roots -----------------------------

def load_roots(path: Path = COURSE_FILE) -> list[str]:
    """Parse first-level chapter titles from the course markdown (one root each)."""
    roots: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*(?:فصل\s+)?\d+\s*[:：.)،-]\s*(.+)$", line)
        if m:
            roots.append(m.group(1).strip())
    if not (1 <= len(roots) <= 10):
        raise ValueError(f"expected 1-10 root chapters, got {len(roots)} — fix the course file first")
    return roots


# ----------------------------- chunk retrieval -----------------------------

def fetch_chunks(query: str, k: int = TOP_K_CHUNKS) -> list[dict]:
    """Vector search the CSV chunk store for a topic title. Returns [{chunk_id, page, text}]."""
    # Local import keeps retrieval and database setup out of module import time.
    from knowledge_graph.stages.stage_02_retrieval.vector_search import embed

    qvec = embed(query)
    return [{"chunk_id": row["chunk_id"], "page": row["page_number"], "text": row["content"]}
            for row in chunk_store.search_all(qvec, k)]


# ----------------------------- LLM + cache -----------------------------

def _cache_key(title: str, depth: int) -> Path:
    h = hashlib.sha256(f"{_norm(title)}\x1f{depth}".encode()).hexdigest()
    return CACHE_DIR / f"{h}.json"


def decompose_topic(title: str, summary_hint: str, depth: int, generate=None,
                    chunks: Optional[list[dict]] = None) -> DecomposeOutput:
    """Split one topic into 3-7 subtopics. Cached: identical (title, depth) never re-calls the LLM."""
    key = _cache_key(title, depth)
    if key.exists():
        return DecomposeOutput.model_validate_json(key.read_text(encoding="utf-8"))

    if chunks is None:
        chunks = fetch_chunks(title)
    messages = build_decompose_messages(title=title, summary_hint=summary_hint, chunks=chunks, depth=depth)
    out = call_llm(messages=messages, response_model=DecomposeOutput, system=DECOMPOSE_SYSTEM, generate=generate)

    # Atomic write: sibling nodes expand concurrently and two identical
    # (title, depth) keys must never leave a torn JSON file behind.
    atomic_write_text(key, out.model_dump_json(indent=2))
    return out


# ----------------------------- recursion -----------------------------

def _new_node(title: str, summary: str, parent_tid: Optional[str], depth: int, root: str,
              context_chunk_ids: Optional[list[str]] = None) -> dict:
    # Identity is the *path*, not (chapter, title): the same topic can legitimately be
    # emitted under two different parents, and hashing only (root, title) collapsed
    # those into one id — two nodes sharing an identity, aliased edges and self-loops.
    # Roots keep the old (root, title) scheme so existing checkpoints still resume.
    tid = _tid(root, title) if parent_tid is None else _tid(root, parent_tid, title)
    node = {
        "temp_id": tid,
        "title": title,
        "summary": summary,
        "depth": depth,
        "root": root,               # syllabus chapter this subtree belongs to (coverage check later)
        "parent_temp_id": parent_tid,
        "is_atomic": False,
        "needs_review": False,
        "children": [],
    }
    if context_chunk_ids:
        node["context_chunk_ids"] = list(context_chunk_ids)
    return node


def _expand_one(node: dict, generate=None) -> dict:
    """Expand a single node in place: retrieve chunks, one LLM call, create children.

    No recursion — the wave driver below processes the children (siblings are
    independent of each other, so they can be expanded concurrently).
    """
    title, depth = node["title"], node["depth"]
    print(f"{'  ' * depth}- {title} (depth {depth})")

    if depth >= MAX_DEPTH:
        # Depth cap reached: force it to be an atom, flag for human review (step 7).
        node["is_atomic"] = True
        node["needs_review"] = True
        return node

    # Keep the chunks the decomposition stage retrieved so the metadata stage can
    # reuse them instead of discarding that context and searching the title only.
    chunks = fetch_chunks(title)
    out = decompose_topic(title, node.get("summary", ""), depth, generate=generate, chunks=chunks)
    context_chunk_ids = [str(chunk["chunk_id"]) for chunk in chunks if chunk.get("chunk_id")]

    seen = {_norm(title)}  # avoid child with same title as parent
    for st in out.subtopics:
        t = _norm(st.title)
        if t in seen:
            continue
        seen.add(t)
        child = _new_node(st.title, st.summary, node["temp_id"], depth + 1, node["root"],
                          context_chunk_ids=context_chunk_ids)
        if st.is_atomic:
            child["is_atomic"] = True
        node["children"].append(child)

    # If every child ended up merged/duplicate (rare), treat this node itself as an atom.
    if not node["children"]:
        node["is_atomic"] = True
        node["needs_review"] = True
    return node


def _expand_tree(root_node: dict, generate=None, workers: int = 1, topic_callback=None) -> dict:
    """Expand a whole root subtree in depth waves.

    A child can only be expanded after its parent produced it, but siblings
    are independent, so every node at the current frontier is expanded at
    once (``workers > 1``) instead of the old depth-first one-at-a-time walk.
    Results are identical: each node still sees the same prompt, and the
    per-(title, depth) LLM cache makes concurrent duplicate calls harmless.
    """
    wave: list[dict] = [root_node]
    while wave:
        for node in wave:
            if topic_callback:
                topic_callback(node["title"], node["depth"])
        if workers > 1 and len(wave) > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_expand_one, node, generate) for node in wave]
                for future in futures:
                    future.result()  # surface the first submitted failure deterministically
        else:
            for node in wave:
                _expand_one(node, generate)
        wave = [
            child
            for node in wave
            for child in node["children"]
            if not child["is_atomic"]
        ]
    return root_node


def expand(node: dict, generate=None, topic_callback=None) -> dict:
    """Expand `node`'s subtree in place until leaves are atomic or MAX_DEPTH is hit.

    Compatibility entry point: expands one node sequentially (see
    ``_expand_tree`` for the parallel path used by ``run``).
    """
    return _expand_tree(node, generate=generate, workers=1, topic_callback=topic_callback)


# ----------------------------- checkpoint -----------------------------

def save_checkpoint(tree: list[dict], path: Path = CHECKPOINT_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tree, ensure_ascii=False, indent=2), encoding="utf-8")


def load_checkpoint(path: Path = CHECKPOINT_PATH) -> Optional[list[dict]]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def iter_atoms(tree: list[dict]):
    """Yield every leaf/atom node in the forest, in document order."""
    for node in tree:
        if node["is_atomic"]:
            yield node
        else:
            yield from iter_atoms(node["children"])


# ----------------------------- entry point -----------------------------

def run(
    generate=None,
    resume: bool = True,
    tree_path: Path = CHECKPOINT_PATH,
    progress_callback=None,
    topic_callback=None,
    workers: Optional[int] = None,
) -> list[dict]:
    """Build the full topic tree for all roots. Safe to interrupt: results are cached.

    Sibling topics at the same depth are expanded concurrently
    (``GRAPH_LLM_CONCURRENCY`` workers, 1 = sequential).
    """
    roots = load_roots(COURSE_FILE)
    tree: list[dict] = []
    done = {n["temp_id"] for n in (load_checkpoint(tree_path) or [])} if resume else set()
    worker_count = _worker_count() if workers is None else max(1, int(workers))

    for index, r in enumerate(roots, start=1):
        root_node = _new_node(r, summary="", parent_tid=None, depth=0, root=r)
        if progress_callback:
            progress_callback(index - 1, len(roots), r)
        if root_node["temp_id"] in done:
            print(f"= {r} (already in checkpoint, skipping)")
            if progress_callback:
                progress_callback(index, len(roots), r)
            continue
        _expand_tree(root_node, generate=generate, workers=worker_count, topic_callback=topic_callback)
        tree.append(root_node)
        save_checkpoint(tree, tree_path)  # save after every root so a crash loses at most one chapter
        if progress_callback:
            progress_callback(index, len(roots), r)
    return tree


if __name__ == "__main__":
    run()
