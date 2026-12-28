"""Single source of truth for the dataset + checkpoint locations.

Every graph stage imports its paths from here. To point the whole
pipeline at a different course dataset, either edit DATASET below or
set LMS_DATASET before launching Python:

    LMS_DATASET=computer-network <your usual command>
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_PACKAGE_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _PACKAGE_DIR.parents[3]

# Folder under src/data/graph_runs/ that the pipeline operates on (read at import time).
# Defaults to the dataset whose chunks live in the configured book_chunks DB.
DATASET: str = os.environ.get("LMS_DATASET", "ai-engineering")

# Root checkpoint directory for the active dataset.
CHECKPOINTS: Path = _PROJECT_ROOT / "src" / "data" / "graph_runs" / DATASET / "checkpoints"

# Course .md that declares the root chapters the graph is built from.
COURSE_FILE: Path = _PROJECT_ROOT / "src" / "data" / "courses" / "ai_engineering.md"

# --- artifact paths -------------------------------------------------------
TREE_PATH: Path = CHECKPOINTS / "tree.json"                 # decompose output
ATOMS_PATH: Path = CHECKPOINTS / "atoms.json"               # atom_meta
EDGES_PATH: Path = CHECKPOINTS / "edges.json"               # prereqs
CROSS_EDGES_PATH: Path = CHECKPOINTS / "cross_edges.json"   # cross_branch

# Shared LLM response cache for all LLM-calling stages.
CACHE_DIR: Path = CHECKPOINTS / "llm_cache"


def atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically (temp file + fsync + os.replace).

    The LLM caches are written from worker threads; two threads resolving the
    same cache key must never leave a half-written JSON file behind for a
    later run to read.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle_id, temp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle_id, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
