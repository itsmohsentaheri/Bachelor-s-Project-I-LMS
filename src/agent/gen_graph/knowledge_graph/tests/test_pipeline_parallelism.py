"""Tests for the graph pipeline's parallel execution and caching seams.

The wave-parallel decomposition, the concurrent prerequisite warm-up, batched
embeddings, and the semantic-verifier disk cache must all produce exactly the
results the sequential versions produced — the speedups are not allowed to
change outputs.
"""
import json
import threading
import time

from knowledge_graph.stages.stage_03_decomposition import decompose
from knowledge_graph.stages.stage_04_prerequisites import prereqs
from knowledge_graph.stages.stage_07_validation.validate import duplicate_atoms
from knowledge_graph.sources.source_support import make_semantic_verifier
from knowledge_graph.stages.stage_05_metadata import atom_meta


# ----------------------------- helpers -----------------------------

def decompose_json(subtopics):
    """Build the raw JSON a decompose call would return."""
    return json.dumps({
        "subtopics": [
            {"title": title, "summary": "A clear summary of the subtopic.", "is_atomic": atomic}
            for title, atomic in subtopics
        ]
    }), {}


class ConcurrencyTracker:
    """Counts how many calls were in flight at once."""

    def __init__(self, delay: float = 0.05):
        self.delay = delay
        self.lock = threading.Lock()
        self.in_flight = 0
        self.max_in_flight = 0
        self.calls = 0

    def __call__(self, messages, system):
        with self.lock:
            self.in_flight += 1
            self.calls += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        time.sleep(self.delay)
        with self.lock:
            self.in_flight -= 1
        return self.respond(messages, system)

    def respond(self, messages, system):
        raise NotImplementedError


def node(title, children=None, is_atomic=False, temp_id=None, depth=1):
    return {
        "temp_id": temp_id or f"id_{title}",
        "title": title,
        "summary": "",
        "depth": depth,
        "root": "Root",
        "parent_temp_id": None,
        "is_atomic": is_atomic,
        "needs_review": False,
        "children": children or [],
    }


# ----------------------------- decomposition waves -----------------------------

def _setup_decompose(tmp_path, monkeypatch, tracker):
    course = tmp_path / "course.md"
    course.write_text("1: Root Chapter\n")
    monkeypatch.setattr(decompose, "COURSE_FILE", course)
    monkeypatch.setattr(decompose, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(decompose, "fetch_chunks", lambda query, k=8: [])
    monkeypatch.setattr(decompose, "CHECKPOINT_PATH", tmp_path / "tree.json")

    class RootTracker(ConcurrencyTracker):
        def respond(self, messages, system):
            text = json.dumps(messages)
            if "Root Chapter" in text and "First" not in text:
                return decompose_json([
                    ("First topic", False),
                    ("Second topic", False),
                    ("Third topic", False),
                    ("Fourth topic", False),
                ])
            return decompose_json([
                ("Leaf one", True),
                ("Leaf two", True),
                ("Leaf three", True),
            ])

    return RootTracker()


def test_decompose_parallel_matches_sequential(tmp_path, monkeypatch):
    tracker = _setup_decompose(tmp_path, monkeypatch, None)

    sequential = decompose.run(generate=tracker, resume=True,
                               tree_path=tmp_path / "tree_seq.json", workers=1)
    parallel = decompose.run(generate=tracker, resume=True,
                             tree_path=tmp_path / "tree_par.json", workers=4)

    assert json.dumps(sequential, sort_keys=True) == json.dumps(parallel, sort_keys=True)
    root = parallel[0]
    assert len(root["children"]) == 4
    # every depth-1 child expanded into 3 atomic leaves
    assert all(len(child["children"]) == 3 for child in root["children"])
    assert all(leaf["is_atomic"] for child in root["children"] for leaf in child["children"])


def test_decompose_siblings_expand_concurrently(tmp_path, monkeypatch):
    tracker = _setup_decompose(tmp_path, monkeypatch, None)
    decompose.run(generate=tracker, resume=True,
                  tree_path=tmp_path / "tree.json", workers=4)
    # 1 root call + 4 sibling calls; the siblings must overlap in time.
    assert tracker.calls == 5
    assert tracker.max_in_flight >= 2


def test_decompose_single_worker_is_sequential(tmp_path, monkeypatch):
    tracker = _setup_decompose(tmp_path, monkeypatch, None)
    decompose.run(generate=tracker, resume=True,
                  tree_path=tmp_path / "tree.json", workers=1)
    assert tracker.calls == 5
    assert tracker.max_in_flight == 1


# ----------------------------- prerequisites warm-up -----------------------------

def edges_json(*edges):
    return json.dumps({"edges": [
        {"prerequisite": p, "dependent": d, "confidence": 0.9, "rationale": "test rationale text"}
        for (p, d) in edges
    ]}), {}


def _prereq_tree():
    return [node("Root", [
        node("Part one", [node("A1", is_atomic=True), node("B1", is_atomic=True)], depth=1),
        node("Part two", [node("A2", is_atomic=True), node("B2", is_atomic=True)], depth=1),
        node("Part three", [node("A3", is_atomic=True), node("B3", is_atomic=True)], depth=1),
    ], depth=0)]


def _prereq_fake_generate(messages, system):
    """Order the parts; the root prompt names the parts but never the leaves."""
    text = json.dumps(messages)
    if "Part three" in text and "A3" in text:
        return edges_json(("A3", "B3"))
    if "Part two" in text and "A2" in text:
        return edges_json(("A2", "B2"))
    if "Part one" in text and "A1" in text:
        return edges_json(("A1", "B1"))
    return edges_json(("Part one", "Part two"), ("Part two", "Part three"))


def test_prereqs_run_matches_sequential_leaf_edges(tmp_path, monkeypatch):
    tree = _prereq_tree()
    tree_path = tmp_path / "tree.json"
    tree_path.write_text(json.dumps(tree))
    monkeypatch.setattr(prereqs, "CACHE_DIR", tmp_path / "cache")

    fake_generate = _prereq_fake_generate

    sequential = prereqs.leaf_edges(json.loads(json.dumps(tree))[0], generate=fake_generate)
    parallel = prereqs.run(generate=fake_generate, tree_path=tree_path,
                           edges_path=tmp_path / "edges.json", workers=4)
    assert {(e["from_temp_id"], e["to_temp_id"]) for e in parallel} == \
           {(e["from_temp_id"], e["to_temp_id"]) for e in sequential}
    # 3 leaf edges inside the parts + 2 transformed edges between part sinks/sources
    assert len(parallel) == 5


def test_prereqs_llm_calls_run_concurrently(tmp_path, monkeypatch):
    tree = _prereq_tree()
    tree_path = tmp_path / "tree.json"
    tree_path.write_text(json.dumps(tree))
    monkeypatch.setattr(prereqs, "CACHE_DIR", tmp_path / "cache")

    class Tracker(ConcurrencyTracker):
        def respond(self, messages, system):
            return _prereq_fake_generate(messages, system)

    tracker = Tracker()
    prereqs.run(generate=tracker, tree_path=tree_path,
                edges_path=tmp_path / "edges.json", workers=4)
    # root + 3 parts = 4 calls, warmed concurrently
    assert tracker.calls == 4
    assert tracker.max_in_flight >= 2


# ----------------------------- batched duplicate detection -----------------------------

def test_duplicate_atoms_uses_batched_embeddings():
    def atom(title, objective):
        return {"temp_id": f"id_{title}", "title": title, "learning_objective": objective}

    a1 = atom("VLANs", "Explain VLAN trunking.")
    a2 = atom("VLANs", "Explain VLAN trunking.")   # same text as a1
    a3 = atom("OSPF", "Explain OSPF areas.")        # different text

    vectors = {}
    def embed_many(texts):
        calls.append(list(texts))
        out = []
        for text in texts:
            if text not in vectors:
                vectors[text] = [float(len(vectors)), 1.0]
            out.append(vectors[text])
        return out

    calls: list[list[str]] = []
    def embed_one(text):
        raise AssertionError("per-text embed_fn must not be used when embed_many_fn is provided")

    dupes = duplicate_atoms([a1, a2, a3], embed_one, embed_many_fn=embed_many, batch_size=2)

    # one batched call per 2 texts (the last batch carries the remainder),
    # not one call per text
    assert [len(batch) for batch in calls] == [2, 1]
    assert [(pair[0]["title"], pair[1]["title"]) for pair in dupes] == [("VLANs", "VLANs")]


# ----------------------------- semantic verifier cache -----------------------------

def _support_case():
    atom = {"title": "VLANs", "summary": "Virtual LANs separate broadcast domains.",
            "learning_objective": "The learner can configure VLAN trunking."}
    passages = [
        {"chunk_id": "c1", "page_number": 10,
         "text": "VLAN trunking carries traffic for multiple VLANs over one link."},
        {"chunk_id": "c2", "page_number": 11,
         "text": "IEEE 802.1Q inserts a VLAN tag into the Ethernet frame."},
    ]
    components = [{"component_id": "k1", "component": "configure VLAN trunking"}]
    verdict_json = json.dumps({
        "components": [{
            "component_id": "k1",
            "component": "configure VLAN trunking",
            "status": "supported",
            "supporting_chunk_ids": ["c1"],
            "evidence": ["VLAN trunking carries traffic"],
        }],
        "notes": "",
    })
    return atom, passages, components, verdict_json


def test_semantic_verifier_caches_verdicts(tmp_path):
    atom, passages, components, verdict_json = _support_case()
    calls = []

    def fake_generate(messages, system):
        calls.append(messages)
        return verdict_json, {}

    verifier = make_semantic_verifier(generate=fake_generate, cache_dir=tmp_path)
    first = verifier(atom, passages, components)
    second = verifier(dict(atom), [dict(p) for p in passages], [dict(c) for c in components])

    assert len(calls) == 1, "the second identical verification must hit the disk cache"
    assert first == second
    assert first["components"][0]["status"] == "supported"
    assert any(path.name.startswith("support_") for path in tmp_path.iterdir())


def test_semantic_verifier_cache_misses_on_changed_atom(tmp_path):
    atom, passages, components, verdict_json = _support_case()
    calls = []

    def fake_generate(messages, system):
        calls.append(messages)
        return verdict_json, {}

    verifier = make_semantic_verifier(generate=fake_generate, cache_dir=tmp_path)
    verifier(atom, passages, components)
    changed = dict(atom, learning_objective="The learner can configure OSPF areas.")
    verifier(changed, passages, components)
    assert len(calls) == 2, "a changed objective must not reuse the cached verdict"


def test_semantic_verifier_without_cache_dir_always_calls():
    atom, passages, components, verdict_json = _support_case()
    calls = []

    def fake_generate(messages, system):
        calls.append(messages)
        return verdict_json, {}

    verifier = make_semantic_verifier(generate=fake_generate)
    verifier(atom, passages, components)
    verifier(atom, passages, components)
    assert len(calls) == 2


# ----------------------------- atom_meta query vector plumbing -----------------------------

def _meta_json(valid_ids):
    return json.dumps({
        "learning_objective": "The learner can explain this concept precisely.",
        "estimated_time_min": 5,
        "difficulty_weight": 3,
        "type": "concept",
        "common_misconceptions": [
            {"id": "m1", "description": "thinks the concept works differently"},
            {"id": "m2", "description": "confuses it with a related concept"},
        ],
        "source_chunk_ids": list(valid_ids),
    }), {}


def test_atom_meta_run_threads_precomputed_query_vectors(tmp_path, monkeypatch):
    def atom(title):
        return {
            "temp_id": f"id_{title}", "title": title, "summary": "", "depth": 2,
            "root": "Root", "parent_temp_id": "id_root", "is_atomic": True,
            "needs_review": False, "children": [],
        }

    tree = [{
        "temp_id": "id_root", "title": "Root", "summary": "", "depth": 0,
        "root": "Root", "parent_temp_id": None, "is_atomic": False,
        "needs_review": False, "children": [atom("Alpha"), atom("Beta")],
    }]
    tree_path = tmp_path / "tree.json"
    tree_path.write_text(json.dumps(tree))
    monkeypatch.setattr(atom_meta, "CACHE_DIR", tmp_path / "cache")

    received: dict[str, list[float] | None] = {}

    def retrieve(a, query_vec=None):
        received[a["title"]] = query_vec
        return [{"chunk_id": "c1", "page": 10, "page_number": 10,
                 "text": "Shared explanation text for the topic.", "provenance": "document"}]

    def embed_queries(atoms):
        embedded.append([a["title"] for a in atoms])
        return {a["temp_id"]: [0.25, 0.75] for a in atoms}

    embedded: list[list[str]] = []
    progress: list[tuple[int, int, str]] = []

    out_tree, n_flagged = atom_meta.run(
        generate=lambda messages, system: _meta_json(["c1"]),
        retrieve=retrieve,
        fetch_by_ids=lambda ids: [],
        tree_path=tree_path,
        atoms_path=tmp_path / "atoms.json",
        embed_queries=embed_queries,
        progress_callback=lambda done, total, root: progress.append((done, total, root)),
    )

    assert n_flagged == 0
    assert embedded == [["Alpha", "Beta"]], "both pending atoms' queries embed in one batch"
    assert received == {"Alpha": [0.25, 0.75], "Beta": [0.25, 0.75]}
    assert all(a.get("learning_objective") for a in out_tree[0]["children"])
    # progress reports cumulative counts against the grand total, once per atom
    assert progress == [(1, 2, "Root"), (2, 2, "Root")]
