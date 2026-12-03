"""Course .md files: the input contract of the whole graph pipeline.

A course file declares the top-level roots (chapters) the knowledge graph is
built from. ``parse_course_file`` is the single parser, ``find_course_file``
locates course files by name, and ``load_roots`` is kept as a backward-compatible
alias for older notebooks.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Union

CHAPTER_RE = re.compile(r"^(\d+)\s*[:.)-]\s*(.+)$")
KV_RE = re.compile(r"^([A-Za-z][^:]*?)\s*:\s*(.+)$")

PKG_DIR = Path(__file__).resolve().parent            # .../src/bachelor_s_project_i_lms/graph
BASE_DIR = PKG_DIR.parent                             # .../src/bachelor_s_project_i_lms
PROJECT_ROOT = BASE_DIR.parent.parent                 # repository root (src layout)
COURSES_DIR = BASE_DIR / "courses"                    # default home of course .md files

# Frozen at import time: monkeypatching PKG_DIR/BASE_DIR/PROJECT_ROOT in tests
# can then never silently widen or narrow the real search list.
SEARCH_DIRS = (COURSES_DIR, BASE_DIR, PROJECT_ROOT)


def find_course_file(name: str) -> Path:
    """Return the path of a course .md file, searched in SEARCH_DIRS."""
    for d in SEARCH_DIRS:
        candidate = Path(d) / name
        if candidate.is_file():
            return candidate
    places = "\n  - ".join(str(d) for d in SEARCH_DIRS)
    raise FileNotFoundError(
        f"course file '{name}' not found. Places I looked:\n  - {places}"
    )


def parse_course_file(path: Union[str, Path]) -> dict:
    """Parse a course .md into metadata + chapters.

    Returns e.g. {'course name': ..., 'course objective': ...,
                  'chapters': {1: 'Computer Networks and the Internet', ...}}.
    Metadata keys are normalized to lowercase; chapter numbers stay integers and
    titles keep inner colons ('4: The Network Layer: Data Plane').
    """
    course: dict = {"chapters": {}}

    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = re.sub(r"^[#*\->\s]+", "", raw_line).strip()
        if not line:
            continue

        if (m := CHAPTER_RE.match(line)):
            num, title = int(m.group(1)), m.group(2).strip()
            course["chapters"][num] = title

        elif (m := KV_RE.match(line)):
            course[m.group(1).strip().lower()] = m.group(2).strip()

    return course


def load_roots(path: Union[str, Path]) -> dict:
    """Backward-compatible alias for parse_course_file()."""
    return parse_course_file(path)