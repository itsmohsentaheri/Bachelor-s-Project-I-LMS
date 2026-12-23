import json

from knowledge_graph.stages.stage_05_metadata.atom_meta import (
    _cache_key,
    atom_meta,
    load_atoms,
    run,
    save_atoms,
)


def atom(title, temp_id=None):
    return {
        "temp_id": temp_id or f"id_{title}",
        "title": title,
        "summary": "",
        "depth": 2,
        "root": "root",
        "parent_temp_id": "id_root",
        "is_atomic": True,
        "needs_review": False,
        "children": [],
    }


def chunks_json(*chunk_ids, text="Routing protocols explanation"):
    return [
        {"chunk_id": cid, "page": 10, "text": f"{text} for {cid}", "provenance": "document"}
        for cid in chunk_ids
    ]


def meta_json(valid_ids, invalid_ids=()):
    """Build raw JSON an atom_meta call would return."""
    misconceptions = [
        {"id": "m1", "description": "thinks the concept works differently"},
        {"id": "m2", "description": "confuses it with a related concept"},
    ]
    return json.dumps(
        {
            "learning_objective": "The learner can explain this concept precisely.",
            "estimated_time_min": 5,
            "difficulty_weight": 3,
            "type": "concept",
            "common_misconceptions": misconceptions,
            "source_chunk_ids": [*valid_ids, *invalid_ids],
        }
    )


def fake_fetch(*chunk_ids):
    def f(query):
        # Mirror real retrieval: the excerpt text is topically about the query.
        return chunks_json(*chunk_ids, text=f"{query} explanation")
    return f


# ----------------------------- provenance -----------------------------

def test_invalid_chunk_ids_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    a = atom("Routing")
    # model cites c1 (real), c9 (invented): only c1 must survive
    out = atom_meta(a, generate=lambda m, s: (meta_json(["c1"], ["c9"]), {}),
                    fetch=fake_fetch("c1", "c2"))
    assert out.source_chunk_ids == ["c1"]
    assert a["source_chunk_ids"] == ["c1"]
    assert a["needs_review"] is False


def test_no_valid_chunks_flags_needs_review(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    a = atom("Routing")
    # model invents every chunk id: nothing survives -> atom flagged, no metadata attached
    out = atom_meta(a, generate=lambda m, s: (meta_json([], ["c9"]), {}),
                    fetch=fake_fetch("c1"))
    assert out is None
    assert a["needs_review"] is True
    assert "learning_objective" not in a


# ----------------------------- cache -----------------------------

def test_atom_meta_cached(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    calls = []

    def fake_generate(messages, system):
        calls.append(messages)
        return meta_json(["c1"]), {}

    a = atom("Routing")
    fetch = fake_fetch("c1", "c2")
    out = atom_meta(a, generate=fake_generate, fetch=fetch)
    assert len(calls) == 1

    a2 = atom("Routing")
    out2 = atom_meta(a2, generate=fake_generate, fetch=fetch)
    assert len(calls) == 1  # cache hit, no second API call
    assert out2 == out


def test_cache_key_covers_chunk_set():
    a = atom("Routing")
    assert _cache_key(a, chunks_json("c1", "c2")).name != _cache_key(a, chunks_json("c1")).name


# ----------------------------- annotation -----------------------------

def test_atom_meta_fills_node_fields(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    a = atom("Routing")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=fake_fetch("c1", "c2"))
    assert a["learning_objective"].startswith("The learner can")
    assert a["estimated_time_min"] == 5
    assert a["difficulty_weight"] == 3
    assert a["type"] == "concept"
    assert len(a["common_misconceptions"]) == 2
    assert a["source_chunk_ids"] == ["c1"]


# ----------------------------- entry point -----------------------------

def test_run_annotates_and_checkpoints(tmp_path, monkeypatch):
    tree = [{
        "temp_id": "id_root", "title": "Root", "summary": "", "depth": 0,
        "root": "Root", "parent_temp_id": None, "is_atomic": False,
        "needs_review": False,
        "children": [atom("Alpha concept"), atom("Beta concept")],
    }]
    tree_path = tmp_path / "tree.json"
    tree_path.write_text(json.dumps(tree))

    def fake_generate(messages, system):
        # both atoms retrieve the same chunks; metadata cites c1
        return meta_json(["c1"]), {}

    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    atoms_path = tmp_path / "atoms.json"
    out_tree, n_flagged = run(generate=fake_generate, fetch=fake_fetch("c1"),
                               tree_path=tree_path, atoms_path=atoms_path)

    assert n_flagged == 0
    assert all(a.get("learning_objective") for a in out_tree[0]["children"])
    saved_tree = json.loads(tree_path.read_text())
    assert saved_tree[0]["children"][0]["source_chunk_ids"] == ["c1"]
    saved_atoms = json.loads(atoms_path.read_text())
    assert [a["title"] for a in saved_atoms] == ["Alpha concept", "Beta concept"]
    assert "children" not in saved_atoms[0]


def test_run_skips_already_annotated(tmp_path, monkeypatch):
    pre = atom("Alpha concept")
    pre["learning_objective"] = "The learner can do A."
    tree = [{
        "temp_id": "id_root", "title": "Root", "summary": "", "depth": 0,
        "root": "Root", "parent_temp_id": None, "is_atomic": False,
        "needs_review": False,
        "children": [pre, atom("Beta concept")],
    }]
    tree_path = tmp_path / "tree.json"
    tree_path.write_text(json.dumps(tree))

    calls = []

    def fake_generate(messages, system):
        calls.append(messages)
        return meta_json(["c1"]), {}

    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    _, n_flagged = run(generate=fake_generate, fetch=fake_fetch("c1"),
                       tree_path=tree_path, atoms_path=tmp_path / "atoms.json")
    assert len(calls) == 1  # only atom B hit the LLM; A was already done
    assert n_flagged == 0


def test_atoms_roundtrip(tmp_path):
    atoms = [{"temp_id": "id_x", "title": "X", "learning_objective": "obj"}]
    save_atoms(atoms, tmp_path / "atoms.json")
    assert load_atoms(tmp_path / "atoms.json") == atoms


# ----------------------------- richer retrieval + relevance -----------------------------

def test_metadata_query_uses_summary_and_objective(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    queries = []

    def fetch(query):
        queries.append(query)
        return [{"chunk_id": "c1", "page": 85, "provenance": "document",
                 "text": "Mahalanobis distance and Euclidean distance formulas"}]

    a = atom("Distance symbols")
    a["summary"] = "Euclidean and Mahalanobis distance formulas"
    a["learning_objective"] = "The learner can compare distances"
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=fetch)
    assert queries
    assert "Distance symbols" in queries[0]
    assert "Mahalanobis distance formulas" in queries[0]
    assert "compare distances" in queries[0]


def test_metadata_embeds_complete_source_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    long_text = "Mahalanobis distance explanation " + ("detail " * 500)
    chunks = [{"chunk_id": "c1", "page": 85, "provenance": "document", "text": long_text}]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=lambda q: chunks)
    assert a["source_chunk_ids"] == ["c1"]
    assert a["source_passages"][0]["text"] == long_text
    assert a["source_passages"][0]["page_number"] == 85
    assert a["source_passages"][0]["provenance"] == "document"
    assert a["source_passages"][0]["content_hash"]
    assert a["source_coverage"] == "verified"


def test_metadata_marks_insufficient_when_selected_chunk_is_irrelevant(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    chunks = [
        {"chunk_id": "c1", "page": 90, "provenance": "document",
         "text": "Naive Bayes classification with independent features."},
        {"chunk_id": "c2", "page": 85, "provenance": "document",
         "text": "Mahalanobis distance formula using the covariance matrix."},
    ]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=lambda q: chunks)
    assert a["learning_objective"]
    assert a["source_passages"] == []
    assert a["source_chunk_ids"] == []
    assert a["source_coverage"] == "insufficient"
    assert a["needs_review"] is True
    assert a["rejected_source_chunk_ids"] == ["c1"]


def test_metadata_keeps_only_relevant_selected_chunks(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    chunks = [
        {"chunk_id": "c1", "page": 90, "provenance": "document",
         "text": "Naive Bayes classification with independent features."},
        {"chunk_id": "c2", "page": 85, "provenance": "document",
         "text": "Mahalanobis distance formula using the covariance matrix."},
    ]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1", "c2"]), {}), fetch=lambda q: chunks)
    assert a["source_chunk_ids"] == ["c2"]
    assert [p["chunk_id"] for p in a["source_passages"]] == ["c2"]
    assert "c1" in a["rejected_source_chunk_ids"]


def test_metadata_rejects_exercise_only_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    chunks = [
        {"chunk_id": "c1", "page": 96, "provenance": "document",
         "text": "تمرینات: Mahalanobis distance exercises and problems."},
    ]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=lambda q: chunks)
    assert a["source_coverage"] == "insufficient"
    assert a["source_passages"] == []


def test_metadata_stores_passages_in_document_order(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    chunks = [
        {"chunk_id": "c2", "page": 86, "provenance": "document",
         "text": "Mahalanobis distance on page 86."},
        {"chunk_id": "c1", "page": 85, "provenance": "document",
         "text": "Mahalanobis distance on page 85."},
    ]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c2", "c1"]), {}), fetch=lambda q: chunks)
    assert [p["page_number"] for p in a["source_passages"]] == [85, 86]
    assert a["source_chunk_ids"] == ["c1", "c2"]
    assert [p["order"] for p in a["source_passages"]] == [0, 1]


def test_metadata_persists_deterministic_status_separately(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    long_text = "Mahalanobis distance explanation " + ("detail " * 500)
    chunks = [{"chunk_id": "c1", "page": 85, "provenance": "document", "text": long_text}]
    a = atom("Mahalanobis distance")
    atom_meta(a, generate=lambda m, s: (meta_json(["c1"]), {}), fetch=lambda q: chunks)
    relevance = a["source_relevance"]
    assert relevance["deterministic_status"] == "verified"
    assert relevance["semantic_status"] == "not_run"
    assert relevance["semantic_upgrade"] is False
    assert "deterministic_components" in relevance
    assert relevance["accepted_chunk_ids"] == ["c1"]
    assert a["source_coverage"] == "verified"


def test_metadata_persists_semantically_verified_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr("knowledge_graph.stages.stage_05_metadata.atom_meta.CACHE_DIR", tmp_path)
    text = "Mahalanobis distance uses covariance; Euclidean distance appears here."
    chunks = [{"chunk_id": "c1", "page": 85, "provenance": "document", "text": text}]
    a = atom("Mahalanobis distance")
    a["summary"] = "Euclidean distance formula in transformed space"
    raw = json.dumps({
        "learning_objective": "The learner can compare Euclidean and Mahalanobis distances",
        "estimated_time_min": 5,
        "difficulty_weight": 3,
        "type": "concept",
        "common_misconceptions": [
            {"id": "m1", "description": "thinks the distances are identical"},
            {"id": "m2", "description": "ignores the covariance term"},
        ],
        "source_chunk_ids": ["c1"],
    })

    def semantic(atom_, accepted, components):
        return {
            "components": [
                {
                    "component_id": component["component_id"],
                    "component": component["component"],
                    "status": "supported",
                    "supporting_chunk_ids": ["c1"],
                    "evidence": [
                        "Mahalanobis distance uses covariance"
                        if "Mahalanobis" in component["component"]
                        else "Euclidean distance appears here"
                    ],
                }
                for component in components
            ],
        }

    atom_meta(a, generate=lambda m, s: (raw, {}), fetch=lambda q: chunks,
              semantic_verifier=semantic)
    assert a["source_coverage"] == "semantically_verified"
    assert a["source_relevance"]["deterministic_status"] == "unverified"
    assert a["source_relevance"]["semantic_status"] == "supported"
    assert a["source_relevance"]["semantic_upgrade"] is True
