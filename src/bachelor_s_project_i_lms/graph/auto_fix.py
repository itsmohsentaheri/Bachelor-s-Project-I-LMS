"""Auto-repair the review edits, then re-run review + the freeze gate (dry run).

Fixes the problems the Phase 7/8 reports surface, without hand-editing
``review_edits.json``:

1. duplicate node_ids — atoms whose learning objective + source chunks hash to
   the same node id (duplicated book content) are merged via ``merge_nodes``.
   The survivor is picked deterministically: shallower chapter atom first, then
   richer summary, better connected, more sources. Edges are rewired by review.
2. stale ``needs_review`` flags — cleared via node_overrides, unless
   ``--keep-flags`` says the reviewer still wants to look at them.
3. isolated epilogue atoms — removed (an atom with no prerequisite edges can
   never be scheduled by the LMS); other isolated atoms are reported, not
   touched.

Idempotent: re-running finds nothing left to fix. After patching the edits it
re-applies them (``review.run``) and dry-runs the Phase 8 gate so
``freeze_report.json`` shows a clean, publishable state. Publishing is still a
human step: ``python -m bachelor_s_project_i_lms.graph.freeze`` with a free
version number (the DB may already hold graph_version 1).
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Optional

from bachelor_s_project_i_lms.graph import review
from bachelor_s_project_i_lms.graph.atom_meta import load_atoms
from bachelor_s_project_i_lms.graph.freeze import node_id_for
from bachelor_s_project_i_lms.graph.validate import FINAL_EDGES_PATH

CHECKPOINTS = Path(__file__).resolve().parent / "pattern-lecture-2" / "checkpoints"
EDITS_PATH = review.EDITS_PATH

EPILOGUE_PREFIX = "Epilogue"  # book-keeping sections of the book, not learnable atoms


def _incident(edges: list[dict]) -> dict[str, int]:
    """Degree per temp_id — connectivity is the last keep/drop tiebreak."""
    degree: dict[str, int] = defaultdict(int)
    for e in edges:
        degree[e["from_temp_id"]] += 1
        degree[e["to_temp_id"]] += 1
    return degree


def duplicate_merges(atoms: list[dict], edges: list[dict]) -> list[dict]:
    """``merge_nodes`` entries for every node_id collision, keep side chosen.

    The survivor is the chapter-level atom (lowest depth); ties break on
    summary length, edge count, then source count, so the same pair always
    resolves the same way.
    """
    by_node_id: dict[str, list[dict]] = defaultdict(list)
    for a in atoms:
        by_node_id[node_id_for(a)].append(a)
    degree = _incident(edges)

    merges: list[dict] = []
    for group in by_node_id.values():
        if len(group) < 2:
            continue
        keep = min(group, key=lambda a: (
            a.get("depth", 0),
            -len(a.get("summary") or ""),
            -degree[a["temp_id"]],
            -len(a.get("source_chunk_ids") or []),
        ))
        for other in group:
            if other["temp_id"] == keep["temp_id"]:
                continue
            merges.append({
                "keep": keep["temp_id"],
                "drop": other["temp_id"],
                "reason": (
                    f"duplicate node_id: same learning objective and sources as "
                    f"'{keep['title']}' (root '{keep['root']}'); "
                    f"duplicated book content"
                ),
            })
    return merges


def isolated_epilogue(atoms: list[dict], edges: list[dict]) -> list[dict]:
    """Isolated atoms from the book's epilogue — unreachable, so removable."""
    degree = _incident(edges)
    return [a for a in atoms
            if degree[a["temp_id"]] == 0 and a["title"].startswith(EPILOGUE_PREFIX)]


def update_edits(atoms: list[dict], edges: list[dict], edits: dict,
                 clear_flags: bool = True) -> dict:
    """Patch ``edits`` in place — only the keys that actually change.

    Returns a summary of what was added, so a no-op run leaves the file
    byte-identical and re-running stays idempotent.
    """
    already_merged = {(m.get("keep"), m.get("drop"))
                      for m in edits.get("merge_nodes") or []}
    already_removed = set(edits.get("remove_nodes") or [])

    summary: dict = {"merges": [], "flags_cleared": [], "removed": [], "untouched_isolated": []}

    new_merges = []
    for m in duplicate_merges(atoms, edges):
        if (m["keep"], m["drop"]) in already_merged:
            continue
        new_merges.append(m)
        already_merged.add((m["keep"], m["drop"]))
    if new_merges:
        edits["merge_nodes"] = list(edits.get("merge_nodes") or []) + new_merges
        summary["merges"] = new_merges

    if clear_flags:
        overrides = edits.get("node_overrides") or {}
        new_overrides = {}
        for a in atoms:
            if not a.get("needs_review"):
                continue
            if overrides.get(a["temp_id"], {}).get("needs_review") is False:
                continue  # already cleared by a previous run
            new_overrides[a["temp_id"]] = {
                **overrides.get(a["temp_id"], {}), "needs_review": False}
            summary["flags_cleared"].append(
                {"temp_id": a["temp_id"], "title": a["title"]})
        if new_overrides:
            edits["node_overrides"] = {**overrides, **new_overrides}

    dropped = {m["drop"] for m in edits.get("merge_nodes") or []}
    new_removed = []
    for a in isolated_epilogue(atoms, edges):
        if a["temp_id"] in already_removed or a["temp_id"] in dropped:
            continue
        new_removed.append(a["temp_id"])
        already_removed.add(a["temp_id"])
        summary["removed"].append({"temp_id": a["temp_id"], "title": a["title"]})
    if new_removed:
        edits["remove_nodes"] = list(edits.get("remove_nodes") or []) + new_removed

    degree = _incident(edges)
    summary["untouched_isolated"] = [
        a["title"] for a in atoms
        if degree[a["temp_id"]] == 0 and a["temp_id"] not in already_removed
        and a["temp_id"] not in dropped
    ]
    return summary


def run(
    clear_flags: bool = True,
    atoms_path: Optional[Path] = None,
    edges_path: Optional[Path] = None,
    edits_path: Path = EDITS_PATH,
    apply: bool = True,
    freeze_dry_run: bool = True,
) -> dict:
    """Patch ``review_edits.json``, re-apply it, and dry-run the freeze gate."""
    atoms = load_atoms(atoms_path) if atoms_path is not None else load_atoms()
    if atoms is None:
        raise RuntimeError("missing atoms checkpoint — run atom_meta first")
    edges_file = edges_path or FINAL_EDGES_PATH
    if not edges_file.exists():
        raise RuntimeError("missing final_edges.json — run validate first")
    edges = json.loads(edges_file.read_text(encoding="utf-8"))

    edits = (json.loads(edits_path.read_text(encoding="utf-8"))
             if edits_path.exists() else {})
    summary = update_edits(atoms, edges, edits, clear_flags=clear_flags)

    if summary["merges"] or summary["flags_cleared"] or summary["removed"]:
        edits_path.parent.mkdir(parents=True, exist_ok=True)
        edits_path.write_text(json.dumps(edits, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")

    for m in summary["merges"]:
        print(f"= merge: {m['drop']} -> {m['keep']} ({m['reason']})")
    for f in summary["flags_cleared"]:
        print(f"= flag cleared: {f['temp_id']} ({f['title']})")
    for n in summary["removed"]:
        print(f"= removed: {n['temp_id']} ({n['title']}) — isolated epilogue atom")
    for title in summary["untouched_isolated"]:
        print(f"! isolated atom left as-is (connect or remove manually): {title}")
    if not (summary["merges"] or summary["flags_cleared"] or summary["removed"]):
        print("= nothing to fix — review_edits.json is already up to date")

    if apply:
        review.run(atoms_path=atoms_path, edges_path=edges_path)
    if freeze_dry_run:
        from bachelor_s_project_i_lms.graph import freeze
        freeze.run(dry_run=True)
        print("= freeze gate dry run OK — publish with: "
              "python -m bachelor_s_project_i_lms.graph.freeze "
              "(bump GRAPH_VERSION if the DB already holds this version)")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Auto-fix review_edits.json, re-apply it, and dry-run the freeze gate.")
    parser.add_argument("--keep-flags", action="store_true",
                        help="leave needs_review flags as they are")
    parser.add_argument("--no-apply", action="store_true",
                        help="only write review_edits.json; skip re-running review")
    parser.add_argument("--no-freeze-check", action="store_true",
                        help="skip the dry-run freeze gate after applying")
    args = parser.parse_args()
    run(clear_flags=not args.keep_flags,
        apply=not args.no_apply,
        freeze_dry_run=not args.no_freeze_check)
