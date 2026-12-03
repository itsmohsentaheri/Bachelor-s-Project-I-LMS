"""Tests for the typed knowledge-graph builder and its Neo4j write path."""
import pytest

from bachelor_s_project_i_lms.graph import freeze, neo4j_store
from bachelor_s_project_i_lms.graph.knowledge_graph import (
    build_knowledge_graph,
    contrast_edges,
    related_edges,
)


def atom(tid, title, root="Ch 1", refs=None, time=8, difficulty=2):
    return {
        "temp_id": tid,
        "title": title,
        "summary": "",
        "depth": 1,
        "root": root,
        "parent_temp_id": "p",
        "is_atomic": True,
        "needs_review": False,
        "learning_objective": f"The learner can explain {title}.",
        "estimated_time_min": time,
        "difficulty_weight": difficulty,
        "type": "concept",
        "common_misconceptions": [
            {"id": f"mis_{tid}", "description": f"Confusing {title}."},
        ],
        "source_chunk_ids": refs or ["chunk_p1_2"],
    }


def edge(u, v, conf=0.8):
    return {"from_temp_id": u, "to_temp_id": v, "confidence": conf,
            "rationale": "test", "origin": "local"}


def tree_with(atoms):
    """One chapter -> one section -> the first two atoms, plus the rest direct."""
    section = {
        "temp_id": "t_sec", "title": "Section A", "summary": "s",
        "depth": 1, "root": "Ch 1", "parent_temp_id": "t_root",
        "is_atomic": False, "needs_review": False,
        "children": [dict(a) for a in atoms[:2]],
    }
    direct = [dict(a) for a in atoms[2:]]
    return [{
        "temp_id": "t_root", "title": "Ch 1", "summary": "", "depth": 0,
        "root": "Ch 1", "parent_temp_id": None, "is_atomic": False,
        "needs_review": False, "children": [section, *direct],
    }]


# ----------------------------- derived edges -----------------------------

def test_related_edges_use_shared_provenance_and_skip_prerequisites():
    atoms = [atom("a", "Alpha", refs=["c1"]),
             atom("b", "Beta", refs=["c1", "c2"]),
             atom("c", "Gamma", refs=["c1"])]
    id_map = {a["temp_id"]: f"n_{a['temp_id']}" for a in atoms}
    kept = related_edges(atoms, [edge("a", "b")], id_map)

    pairs = {(e["from_id"], e["to_id"]) for e in kept}
    assert ("n_a", "n_c") in pairs  # shared chunk, no prerequisite
    assert ("n_a", "n_b") not in pairs  # prerequisite is the stronger relation
    assert all(e["score"] > 0 and "shared" in e["reason"] for e in kept)


def test_contrast_edges_flag_confusable_siblings():
    atoms = [atom("a", "Socket Programming Basics"),
             atom("b", "Socket Programming Advanced"),
             atom("c", "Routing Tables")]
    id_map = {a["temp_id"]: f"n_{a['temp_id']}" for a in atoms}
    kept = contrast_edges(atoms, [], id_map)
    assert [(e["from_id"], e["to_id"]) for e in kept] == [("n_a", "n_b")]
    assert "confusable" in kept[0]["reason"]


# ----------------------------- hierarchy + analytics -----------------------------

def test_build_knowledge_graph_links_hierarchy_and_analytics():
    atoms = [atom("a", "Alpha", refs=["c1"]),
             atom("b", "Beta", refs=["c2"]),
             atom("c", "Gamma", refs=["c3"])]
    _, id_map = freeze.build_node_rows(atoms, version=1)
    kg = build_knowledge_graph(atoms, [edge("a", "b")], tree_with(atoms), 1,
                               course="Networks", kind="textbook", id_map=id_map)

    assert [t["title"] for t in kg["topics"]] == ["Ch 1"]
    assert [s["section_id"] for s in kg["sections"]] == ["t_sec"]
    assert kg["topics"][0]["atom_count"] == 3

    # every atom belongs to the chapter; only the section's atoms belong to it
    topic_links = {p["node_id"] for p in kg["part_of_topics"]}
    assert topic_links == set(id_map.values())
    section_links = {p["node_id"] for p in kg["part_of_sections"]}
    assert section_links == {id_map["a"], id_map["b"]}

    by_id = {r["node_id"]: r for r in kg["atom_analytics"]}
    assert by_id[id_map["a"]]["is_foundational"] is True
    assert by_id[id_map["b"]]["learning_stage"] == 1
    assert by_id[id_map["b"]]["is_terminal"] is True

    assert kg["stats"]["n_prerequisite_edges"] == 1
    assert kg["stats"]["n_misconceptions"] == 3
    assert kg["stats"]["n_source_chunks"] == 3


def test_build_knowledge_graph_maps_misconceptions_and_chunks():
    atoms = [atom("a", "Alpha", refs=["chunk_p7_1"])]
    _, id_map = freeze.build_node_rows(atoms, version=1)
    kg = build_knowledge_graph(atoms, [], tree_with(atoms), 1, id_map=id_map)

    assert kg["chunks"] == [{"graph_version": 1, "chunk_id": "chunk_p7_1", "page": 7}]
    assert kg["grounded_in"] == [{"node_id": id_map["a"], "chunk_id": "chunk_p7_1"}]
    assert kg["misconceptions"][0]["misconception_id"] == "mis_a"
    assert kg["has_misconception"] == [{"node_id": id_map["a"],
                                        "misconception_id": "mis_a"}]


# ----------------------------- rich store -----------------------------

class _Record:
    def __init__(self, data):
        self.data = data

    def __getitem__(self, key):
        return self.data[key]


class _Result:
    def __init__(self, row):
        self.row = row

    def single(self):
        return self.row


class _FakeSession:
    def __init__(self):
        self.calls = []
        self.runs = []

    def run(self, query, **params):
        self.runs.append((query, params))
        return _Result(None)

    def execute_write(self, work, *args):
        edge_rows = args[1]

        def run(query, **params):
            self.calls.append((query, params))
            if "RETURN count(r)" in query:
                return _Result(_Record({"n": len(edge_rows)}))
            return _Result(None)

        class _Tx:
            pass

        tx = _Tx()
        tx.run = run
        return work(tx, *args)


def test_store_graph_with_kg_writes_rich_ontology():
    atoms = [atom("a", "Alpha", refs=["c1"]),
             atom("b", "Beta", refs=["c1"])]
    node_rows, id_map = freeze.build_node_rows(atoms, version=1)
    edge_rows = freeze.build_edge_rows([edge("a", "b")], id_map, version=1)
    kg = build_knowledge_graph(atoms, [edge("a", "b")], tree_with(atoms), 1,
                               course="Networks", kind="textbook", id_map=id_map)

    session = _FakeSession()
    out = neo4j_store.store_graph(session, node_rows, edge_rows, 1,
                                  course="Networks", kind="textbook", kg=kg)

    queries = [q for q, _ in session.calls]
    assert any("MERGE (c:Course" in q for q in queries)
    assert any("MERGE (sec:Section" in q for q in queries)
    assert any("PART_OF" in q for q in queries)
    assert any("RELATED_TO" in q for q in queries)
    assert any("GROUNDED_IN" in q for q in queries)
    assert any("HAS_MISCONCEPTION" in q for q in queries)
    assert queries[-1].__contains__("status = 'frozen'")  # freeze stays last
    assert out["n_related_edges"] == len(kg["related"])
    assert out["n_sections"] == 1


def test_store_graph_without_kg_keeps_flat_result_shape():
    atoms = [atom("a", "Alpha"), atom("b", "Beta")]
    node_rows, id_map = freeze.build_node_rows(atoms, version=1)
    edge_rows = freeze.build_edge_rows([edge("a", "b")], id_map, version=1)
    out = neo4j_store.store_graph(_FakeSession(), node_rows, edge_rows, 1)
    assert out == {"version": 1, "n_nodes": 2, "n_edges": 1, "n_topics": 1}


def test_store_graph_rejects_dangling_rich_reference():
    atoms = [atom("a", "Alpha")]
    node_rows, id_map = freeze.build_node_rows(atoms, version=1)
    kg = build_knowledge_graph(atoms, [], tree_with(atoms), 1, id_map=id_map)
    kg["related"] = [{"from_id": id_map["a"], "to_id": "n_missing",
                      "score": 1.0, "reason": "x"}]
    with pytest.raises(neo4j_store.GraphStoreError, match="rich graph references"):
        neo4j_store.store_graph(_FakeSession(), node_rows, [], 1, kg=kg)
