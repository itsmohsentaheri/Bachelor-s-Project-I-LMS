"""Single source of truth for the dataset + checkpoint locations.

Every graph stage imports its paths from here. To point the whole
pipeline at a different course dataset, either edit DATASET below or
set LMS_DATASET before launching Python:

    LMS_DATASET=computer-network <your usual command>
"""
from __future__ import annotations

import os
from pathlib import Path

_GRAPH_DIR = Path(__file__).resolve().parent
_BASE_DIR = _GRAPH_DIR.parent

# Folder under graph/ that the pipeline operates on (read at import time).
# Defaults to the dataset whose chunks live in the configured book_chunks DB.
DATASET: str = os.environ.get("LMS_DATASET", "ai-engineering")

# Root checkpoint directory for the active dataset.
CHECKPOINTS: Path = _GRAPH_DIR / DATASET / "checkpoints"

# Course .md that declares the root chapters the graph is built from.
_COURSE_FILES = {
    "ai-engineering": "ai_engineering.md",
    "computer-network": "computer_networks.md",
}
COURSE_FILE: Path = _BASE_DIR / "courses" / _COURSE_FILES.get(DATASET, "ai_engineering.md")

# --- artifact paths -------------------------------------------------------
TREE_PATH: Path = CHECKPOINTS / "tree.json"                 # decompose output
ATOMS_PATH: Path = CHECKPOINTS / "atoms.json"               # atom_meta
EDGES_PATH: Path = CHECKPOINTS / "edges.json"               # prereqs
CROSS_EDGES_PATH: Path = CHECKPOINTS / "cross_edges.json"   # cross_branch

# Shared LLM response cache for all LLM-calling stages.
CACHE_DIR: Path = CHECKPOINTS / "llm_cache"
