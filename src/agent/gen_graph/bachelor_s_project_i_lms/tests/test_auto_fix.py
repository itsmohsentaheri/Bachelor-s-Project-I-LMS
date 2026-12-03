import json

from bachelor_s_project_i_lms.graph.auto_fix import (
    duplicate_merges,
    isolated_epilogue,
    update_edits,
)
from bachelor_s_project_i_lms.graph.freeze import check_gate
from bachelor_s_project_i_lms.graph.review import apply_edits


def edge(u, v, conf=0.8, origin="local"):
    return {"from_temp_id": u, "to_temp_id": v, "confidence": conf,
            "rationale": "test edge", "origin": origin}


def atom(tid, title, depth=1, root="r", needs_review=False, summary="s", sources=None):
    return {"temp_id": tid, "title": title, "summary": summary, "depth": depth,
            "root": root, "parent_temp_id": "p", "is_atomic": True,
            "needs_review": needs_review,
            "learning_objective": f"The learner can explain {title}.",
            "estimated_time_min": 8, "difficulty_weight": 2, "type": "concept",
            "source_chunk_ids": sources or ["chunk_p1_2"]}


# ----------------------------- detection -----------------------------

def test_duplicate_merges_keep_the_chapter_level_atom():
    canonical = atom("a", "Inference Performance Metrics", depth=1)
    duplicate = atom("b", "Inference Performance Metrics", depth=4)
    merges = duplicate_merges([canonical, duplicate], [edge("a", "c")])

    assert merges == [{"keep": "a", "drop": "b",
                       "reason": merges[0]["reason"]}]
    assert "Inference Performance Metrics" in merges[0]["reason"]


def test_duplicate_merges_break_depth_ties_on_summary_then_edges():
    shallow = atom("a", "Alpha", depth=2, summary="short")
    shallow_rich = atom("b", "Alpha", depth=2, summary="a much richer summary")
    merges = duplicate_merges([shallow, shallow_rich], [edge("a", "x")])

    assert merges[0]["keep"] == "b" and merges[0]["drop"] == "a"


def test_distinct_objectives_are_not_merged():
    assert duplicate_merges([atom("a", "Alpha"), atom("b", "Beta")], []) == []


def test_isolated_epilogue_is_detected_only_when_unconnected():
    lone = atom("a", "Epilogue Author Reflection")
    linked = atom("b", "Epilogue Foundation Models Outlook")
    found = isolated_epilogue([lone, linked], [edge("b", "c")])

    assert [a["temp_id"] for a in found] == ["a"]


# ----------------------------- update_edits -----------------------------

def test_update_edits_merges_clears_flags_and_removes_epilogue():
    atoms = [
        atom("a", "Inference Performance Metrics", depth=1),
        atom("b", "Inference Performance Metrics", depth=4),
        atom("f", "Model Loading", needs_review=True),
        atom("e", "Epilogue Reader Engagement"),
        atom("x", "Connected Atom"),
    ]
    edges = [edge("b", "x"), edge("a", "x")]
    edits = {"node_overrides": {"f": {"needs_review": True}}}

    summary = update_edits(atoms, edges, edits)

    assert [(m["keep"], m["drop"]) for m in summary["merges"]] == [("a", "b")]
    assert [f["temp_id"] for f in summary["flags_cleared"]] == ["f"]
    assert [n["temp_id"] for n in summary["removed"]] == ["e"]
    assert edits["node_overrides"]["f"] == {"needs_review": False}
    assert edits["remove_nodes"] == ["e"]
    # 'f' stays isolated but is a real topic: reported, not removed
    assert summary["untouched_isolated"] == ["Model Loading"]


def test_update_edits_is_idempotent_and_leaves_other_isolated_atoms():
    alpha = atom("a", "Alpha")
    lonely = {**atom("lonely", "A Real Topic"),
              "learning_objective": "The learner can explain a real topic."}
    edits = {"remove_nodes": ["lonely"]}

    summary = update_edits([alpha, lonely], [], edits)

    assert summary["merges"] == []
    assert edits["remove_nodes"] == ["lonely"]  # not duplicated
    # 'a' is isolated but not an epilogue atom: reported, not removed
    assert summary["untouched_isolated"] == ["Alpha"]


def test_update_edits_respects_keep_flags():
    atoms = [atom("a", "Alpha", needs_review=True)]
    edits = {}

    summary = update_edits(atoms, [], edits, clear_flags=False)

    assert summary["flags_cleared"] == []
    assert edits == {}


# ----------------------------- end to end -----------------------------

def test_fixed_graph_passes_the_freeze_gate():
    atoms = [
        atom("a", "Inference Performance Metrics", depth=1),
        atom("b", "Inference Performance Metrics", depth=4),
        atom("e", "Epilogue Reader Engagement"),
        atom("c", "Context Construction"),
        atom("f", "Model Loading", needs_review=True),
    ]
    edges = [edge("b", "c"), edge("a", "c")]
    edits = {}
    update_edits(atoms, edges, edits)

    fixed_atoms, fixed_edges, report = apply_edits(atoms, edges, edits)
    assert report["errors"] == [] and report["cycles"] == []

    gate = check_gate(fixed_atoms, fixed_edges, chunk_ids={"chunk_p1_2"},
                      tree_roots=None)
    assert gate["errors"] == []
    assert gate["warnings"] == []  # flags were cleared, epilogue removed
    assert gate["stats"]["n_atoms"] == 3  # 5 - 1 merge - 1 epilogue removal
