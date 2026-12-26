import json

from knowledge_graph.sources.atom_sources import build_source_passages
from knowledge_graph.stages.stage_08_review_publish.freeze import (
    build_node_rows,
    check_gate,
    node_id_for,
)


DOC = "a" * 64


def make_atom(temp_id="a1", title="Mahalanobis distance", text="Mahalanobis distance formula"):
    passages = build_source_passages([
        {"chunk_id": DOC[:16] + "_p85_c1", "page_number": 85,
         "content": text, "provenance": "document"},
    ], DOC)
    return {
        "temp_id": temp_id,
        "title": title,
        "root": "Chapter 1",
        "learning_objective": f"The learner can explain {title}.",
        "type": "concept",
        "difficulty_weight": 2,
        "estimated_time_min": 5,
        "needs_review": False,
        "common_misconceptions": [],
        "source_chunk_ids": [passage["chunk_id"] for passage in passages],
        "source_passages": passages,
        "source_coverage": "verified",
    }


def test_old_graph_version_retains_its_original_snapshots():
    v1_atom = make_atom(text="Mahalanobis distance formula (version 1)")
    v2_atom = make_atom(text="Mahalanobis distance formula (version 2)")
    v1_rows, _ = build_node_rows([v1_atom], version=1)
    v2_rows, _ = build_node_rows([v2_atom], version=2)
    v1_passages = json.loads(v1_rows[0]["source_passages"])
    v2_passages = json.loads(v2_rows[0]["source_passages"])
    assert v1_passages[0]["text"] == "Mahalanobis distance formula (version 1)"
    assert v2_passages[0]["text"] == "Mahalanobis distance formula (version 2)"
    assert v1_rows[0]["graph_version"] == 1
    assert v2_rows[0]["graph_version"] == 2


def test_content_hash_participates_in_atom_identity():
    first = make_atom(text="same text")
    second = make_atom(text="changed text")
    assert node_id_for(first) == node_id_for(make_atom(text="same text"))
    assert node_id_for(first) != node_id_for(second)


def test_new_version_does_not_silently_reuse_stale_source_mapping():
    old = make_atom(text="old extracted text")
    new = make_atom(text="new extracted text")
    old_rows, _ = build_node_rows([old], version=1)
    new_rows, _ = build_node_rows([new], version=2)
    assert old_rows[0]["node_id"] != new_rows[0]["node_id"]
    assert json.loads(new_rows[0]["source_passages"])[0]["content_hash"] != \
        json.loads(old_rows[0]["source_passages"])[0]["content_hash"]


def test_gate_accepts_embedded_snapshots_without_chunk_store():
    atoms = [make_atom()]
    gate = check_gate(atoms, [], chunk_ids=set())
    assert gate["errors"] == []


def test_gate_rejects_tampered_embedded_snapshot():
    atom = make_atom()
    atom["source_passages"][0]["text"] = "tampered"
    gate = check_gate([atom], [], chunk_ids=set())
    assert any("content_hash mismatch" in error for error in gate["errors"])


def test_gate_retains_insufficient_coverage_atom_as_warning():
    atom = make_atom()
    atom["source_chunk_ids"] = []
    atom["source_passages"] = []
    atom["source_coverage"] = "insufficient"
    atom["needs_review"] = True
    gate = check_gate([atom], [], chunk_ids=set())
    assert gate["errors"] == []
    assert any("insufficient source coverage" in warning for warning in gate["warnings"])


def test_course_plan_cannot_mix_graph_versions():
    from process.stages.stage_02_adaptive_teaching import planner

    chapter = {"title": "Chapter 1", "index": 0}
    atoms = [{"node_id": "a1", "title": "One", "learning_objective": "Understand One",
              "difficulty_weight": 3, "estimated_time_min": 5}]
    plan = planner.build_teaching_plan(chapter, atoms, [], graph_version=1)
    assert planner.validate_plan(plan, ["a1"], graph_version=1) == []
    assert planner.validate_plan(plan, ["a1"], graph_version=2)
    assert not planner.plan_is_reusable(plan, ["a1"], graph_version=2,
                                        revision=plan["profile_revision"])


def test_semantically_verified_status_and_deterministic_status_survive_freeze():
    atom = make_atom()
    atom["source_coverage"] = "semantically_verified"
    atom["source_relevance"] = {
        "status": "semantically_verified",
        "deterministic_status": "unverified",
        "semantic_status": "supported",
        "semantic_upgrade": True,
    }
    rows, _ = build_node_rows([atom], version=3)
    assert rows[0]["source_coverage"] == "semantically_verified"
    relevance = json.loads(rows[0]["source_relevance"])
    assert relevance["deterministic_status"] == "unverified"
    assert relevance["semantic_status"] == "supported"
    assert relevance["semantic_upgrade"] is True


def test_gate_accepts_semantically_verified_atom():
    atom = make_atom()
    atom["source_coverage"] = "semantically_verified"
    gate = check_gate([atom], [], chunk_ids=set())
    assert gate["errors"] == []
