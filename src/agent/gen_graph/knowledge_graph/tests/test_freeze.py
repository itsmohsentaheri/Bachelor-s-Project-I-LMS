import json

import pytest

from knowledge_graph.stages.stage_08_review_publish import review
from knowledge_graph.stages.stage_08_review_publish.freeze import (
    build_edge_rows,
    build_node_rows,
    check_gate,
    check_staleness,
    dedupe_atoms,
    dedupe_edges,
    node_id_for,
    normalize_text,
    publish,
    run,
)


def atom(tid, title="Alpha", objective=None, root="Ch 1", refs=None):
    return {
        "temp_id": tid,
        "title": title,
        "summary": "",
        "depth": 1,
        "root": root,
        "parent_temp_id": "p",
        "is_atomic": True,
        "needs_review": False,
        "learning_objective": objective or f"The learner can explain {title}.",
        "estimated_time_min": 8,
        "difficulty_weight": 2,
        "type": "concept",
        "common_misconceptions": [],
        "source_chunk_ids": refs or ["chunk_p1_2"],
    }


def edge(u, v, conf=0.8, origin="local"):
    return {"from_temp_id": u, "to_temp_id": v, "confidence": conf,
            "rationale": "test edge", "origin": origin}


# ----------------------------- identity -----------------------------

def test_normalize_text():
    assert normalize_text("  The   Learner\nCan EXPLAIN ") == "the learner can explain"


def test_node_id_is_stable_and_sensitive():
    a = atom("a")
    assert node_id_for(a) == node_id_for(dict(a))
    assert node_id_for(a) == node_id_for({**a, "title": "Renamed"})
    assert node_id_for(a) != node_id_for({**a, "learning_objective": "different"})
    assert node_id_for(a) != node_id_for({**a, "source_chunk_ids": ["chunk_p9_9"]})


def test_node_id_ignores_source_order():
    a = atom("a", refs=["chunk_p1_2", "chunk_p3_4"])
    b = atom("a", refs=["chunk_p3_4", "chunk_p1_2"])
    assert node_id_for(a) == node_id_for(b)


def test_node_id_falls_back_to_title_when_unannotated():
    # needs_review atoms carry no objective/source chunks; they must still get
    # distinct ids so an unattended publish cannot collide on them.
    def bare(tid, title):
        a = atom(tid, title=title)
        a["learning_objective"] = None
        a["source_chunk_ids"] = []
        return a

    a = bare("a", "Alpha")
    b = bare("b", "Beta")
    assert node_id_for(a) != node_id_for(b)
    assert node_id_for(a) == node_id_for(dict(a))
    # an annotated atom never collides with an unannotated one
    assert node_id_for(a) != node_id_for(atom("a"))


def test_dedupe_atoms_keeps_first_and_rewires_edges():
    dup = dict(atom("a"), temp_id="a2")  # same objective + refs, new tree slot
    unique, id_map = dedupe_atoms([atom("a"), dup, atom("b", title="Beta")])
    assert [a["temp_id"] for a in unique] == ["a", "b"]
    assert id_map["a"] == id_map["a2"]  # the dropped duplicate still maps
    assert set(id_map) == {"a", "a2", "b"}


def test_dedupe_edges_keeps_best_per_pair():
    _, id_map = build_node_rows([atom("a"), atom("b", title="Beta")], version=1)
    weak = edge("a", "b", conf=0.4)
    strong = edge("a", "b", conf=0.9)
    manual = edge("a", "b", conf=0.9, origin="manual")  # tie: origin breaks it
    rows = build_edge_rows([weak, strong, manual, edge("b", "a")], id_map, version=1)
    kept = dedupe_edges(rows)
    assert len(kept) == 2
    by_pair = {(e["from_id"], e["to_id"]): e for e in kept}
    assert by_pair[(id_map["a"], id_map["b"])]["origin"] == "manual"  # origin breaks the confidence tie
    assert by_pair[(id_map["a"], id_map["b"])]["confidence"] == 0.9   # ...but never beats higher confidence
    assert by_pair[(id_map["b"], id_map["a"])]["confidence"] == 0.8


# ----------------------------- rows -----------------------------

def test_build_rows_maps_fields_and_ids():
    atoms = [atom("a"), atom("b", title="Beta")]
    rows, id_map = build_node_rows(atoms, version=1)
    assert id_map["a"] == rows[0]["node_id"]
    assert rows[0]["parent_topic"] == "Ch 1"
    assert rows[0]["source_ref"] == ["chunk_p1_2"]
    assert json.loads(rows[0]["misconceptions"]) == []
    assert [row["toc_order"] for row in rows] == [0, 1]  # document order preserved

    edge_rows = build_edge_rows([edge("a", "b")], id_map, version=1)
    assert edge_rows[0]["from_id"] == id_map["a"]
    assert edge_rows[0]["to_id"] == id_map["b"]
    assert edge_rows[0]["graph_version"] == 1


def test_build_rows_tolerate_unannotated_atoms():
    # a needs_review atom from the real pipeline lacks every metadata key
    # (atom_meta skips ungrounded atoms entirely); rows must still build.
    bare = atom("c")
    for key in ("learning_objective", "estimated_time_min", "difficulty_weight",
                "type", "common_misconceptions", "source_chunk_ids"):
        bare.pop(key)
    rows, _ = build_node_rows([bare], version=1)
    assert rows[0]["learning_objective"] is None
    assert rows[0]["needs_review"] is False
    assert rows[0]["source_ref"] == []


# ----------------------------- gate -----------------------------

def test_gate_passes_clean_graph():
    atoms = [atom("a"), atom("b", title="Beta")]
    report = check_gate(atoms, [edge("a", "b")], chunk_ids={"chunk_p1_2"},
                        tree_roots=["Ch 1"])
    assert report["errors"] == []
    assert report["stats"]["n_atoms"] == 2


def test_gate_rejects_bad_metadata():
    atoms = [atom("a"), atom("b", title="Beta")]
    atoms[0]["learning_objective"] = ""
    atoms[1]["type"] = "video"
    atoms[1]["difficulty_weight"] = 9
    atoms[1]["estimated_time_min"] = 0
    atoms[1]["source_chunk_ids"] = []
    errors = check_gate(atoms, [])["errors"]
    assert any("missing learning_objective" in e for e in errors)
    assert any("invalid type" in e for e in errors)
    assert any("difficulty_weight" in e for e in errors)
    assert any("estimated_time_min" in e for e in errors)
    assert any("no source_ref" in e for e in errors)


def test_gate_rejects_duplicate_node_id():
    atoms = [atom("a"), atom("b")]
    errors = check_gate(atoms, [])["errors"]
    assert any("duplicate node_id" in e for e in errors)


def test_gate_rejects_bad_edges():
    atoms = [atom("a"), atom("b", title="Beta")]
    errors = check_gate(atoms, [
        edge("a", "b"),
        edge("a", "b"),
        edge("a", "a"),
        edge("a", "zzz"),
    ])["errors"]
    assert any("duplicate" in e for e in errors)
    assert any("self-loop" in e for e in errors)
    assert any("unknown endpoint" in e for e in errors)


def test_gate_rejects_cycle():
    atoms = [atom("a"), atom("b", title="Beta")]
    errors = check_gate(atoms, [edge("a", "b"), edge("b", "a")])["errors"]
    assert any(e.startswith("cycle:") for e in errors)


def test_gate_rejects_missing_chunk_and_root():
    atoms = [atom("a")]
    errors = check_gate(atoms, [], chunk_ids={"other"}, tree_roots=["Ch 1", "Ch 2"])["errors"]
    assert any("not in book_chunks" in e for e in errors)
    assert any("without atoms" in e for e in errors)


def test_gate_warns_on_needs_review():
    atoms = [atom("a")]
    atoms[0]["needs_review"] = True
    report = check_gate(atoms, [])
    assert report["errors"] == []
    assert report["warnings"]


# ----------------------------- staleness -----------------------------

def test_staleness_accepts_faithful_review():
    atoms = [atom("a"), atom("b", title="Beta")]
    final_edges = [edge("a", "b")]
    edits = {"node_overrides": {"a": {"needs_review": False}}, "manual_edges": [], "removed_edges": []}
    reviewed_atoms, reviewed_edges, _ = review.apply_edits(atoms, final_edges, edits)
    assert check_staleness(reviewed_atoms, reviewed_edges, atoms, final_edges, edits) == []


def test_staleness_detects_drift():
    atoms = [atom("a"), atom("b", title="Beta")]
    final_edges = [edge("a", "b")]
    reviewed_atoms, reviewed_edges, _ = review.apply_edits(atoms, final_edges, {})
    assert check_staleness(reviewed_atoms, [], atoms, final_edges, {})
    assert any("edge set differs" in e
               for e in check_staleness(reviewed_atoms, [], atoms, final_edges, {}))


# ----------------------------- publish -----------------------------

class _Record:
    """Minimal stand-in for a neo4j Result record (mapping access)."""

    def __init__(self, data):
        self.data = data

    def __getitem__(self, key):
        return self.data[key]


class _Result:
    """Minimal stand-in for a neo4j Result: .single() returns one record or None."""

    def __init__(self, row):
        self.row = row

    def single(self):
        return self.row


class _FakeTx:
    """Records every Cypher statement a unit-of-work transaction runs."""

    def __init__(self, existing=None):
        self.calls = []
        self.existing = existing

    def run(self, query, **params):
        self.calls.append((query, params))
        if "RETURN count(r)" in query:
            n_edges = getattr(self, "_n_edges", 0)
            return _Result(_Record({"n": n_edges}))
        return _Result(self.existing)


class _FakeSession:
    """Minimal stand-in for a neo4j Session: execute_write(work, *args)."""

    def __init__(self, existing=None):
        self.tx = _FakeTx(existing)
        self.runs = []

    def run(self, query, **params):
        self.runs.append((query, params))
        return _Result(None)

    def execute_write(self, work, *args):
        self.tx._n_edges = len(args[1])  # edge_rows: for the count check
        return work(self.tx, *args)


def test_publish_stores_in_neo4j_then_freezes():
    session = _FakeSession()
    atoms = [atom("a"), atom("b", title="Beta")]
    out = publish(session, atoms, [edge("a", "b")], version=1, notes="x")
    assert out["n_nodes"] == 2 and out["n_edges"] == 1
    # constraints ensured before the write transaction
    assert all("CREATE CONSTRAINT" in q for q, _ in session.runs)
    queries = [q for q, _ in session.tx.calls]
    assert "MATCH (g:GraphVersion" in queries[0]  # existing-version check first
    assert any("MERGE (g:GraphVersion" in q for q in queries)
    assert any("MERGE (n:Atom" in q and "UNWIND $atoms" in q for q in queries)
    assert any("PREREQUISITE_OF" in q and "UNWIND $edges" in q for q in queries)
    assert any("status = 'frozen'" in q for q in queries)  # frozen last
    # the atoms carry their stable node ids into the transaction
    atom_query, atom_params = next(c for c in session.tx.calls if "MERGE (n:Atom" in c[0])
    assert {row["node_id"] for row in atom_params["atoms"]} == set(out["id_map"].values())
    assert all(row["graph_version"] == 1 for row in atom_params["atoms"])


def test_publish_refuses_existing_version():
    session = _FakeSession(existing=_Record({"status": "frozen"}))
    with pytest.raises(RuntimeError, match="already exists"):
        publish(session, [atom("a")], [], version=1)
    # the version check ran, but nothing was written after it
    assert len(session.tx.calls) == 1


# ----------------------------- entry point -----------------------------

def _write_inputs(tmp_path, atoms, final_edges, edits):
    atoms_path = tmp_path / "atoms.json"
    atoms_path.write_text(json.dumps(atoms), encoding="utf-8")
    edges_path = tmp_path / "final_edges.json"
    edges_path.write_text(json.dumps(final_edges), encoding="utf-8")
    edits_path = tmp_path / "review_edits.json"
    edits_path.write_text(json.dumps(edits), encoding="utf-8")
    reviewed_atoms, reviewed_edges, _ = review.apply_edits(atoms, final_edges, edits)
    ra = tmp_path / "reviewed_atoms.json"
    ra.write_text(json.dumps(reviewed_atoms), encoding="utf-8")
    re_ = tmp_path / "reviewed_edges.json"
    re_.write_text(json.dumps(reviewed_edges), encoding="utf-8")
    return atoms_path, edges_path, edits_path, ra, re_


def test_run_dry_run_end_to_end(tmp_path):
    atoms = [atom("a"), atom("b", title="Beta")]
    paths = _write_inputs(tmp_path, atoms, [edge("a", "b")],
                          {"node_overrides": {}, "manual_edges": [], "removed_edges": []})
    report = run(
        dry_run=True,
        reviewed_atoms_path=paths[3],
        reviewed_edges_path=paths[4],
        atoms_path=paths[0],
        final_edges_path=paths[1],
        edits_path=paths[2],
        tree_path=None,
        report_path=tmp_path / "freeze_report.json",
        check_db=False,
    )
    assert report["errors"] == []
    assert report["stats"]["n_atoms"] == 2


def test_run_refuses_stale_review(tmp_path):
    atoms = [atom("a"), atom("b", title="Beta")]
    paths = _write_inputs(tmp_path, atoms, [edge("a", "b")],
                          {"node_overrides": {}, "manual_edges": [], "removed_edges": []})
    paths[4].write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(RuntimeError):
        run(
            dry_run=True,
            reviewed_atoms_path=paths[3],
            reviewed_edges_path=paths[4],
            atoms_path=paths[0],
            final_edges_path=paths[1],
            edits_path=paths[2],
            tree_path=None,
            report_path=tmp_path / "freeze_report.json",
            check_db=False,
        )
