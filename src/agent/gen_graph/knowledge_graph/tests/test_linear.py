"""Tests for the table-of-contents (linear) traversal."""
import csv
import json

from knowledge_graph.stages.stage_09_linear_traversal import linear


def atom(tid, title, root, depth, parent):
    return {
        "temp_id": tid,
        "title": title,
        "summary": "",
        "depth": depth,
        "root": root,
        "parent_temp_id": parent,
        "is_atomic": True,
        "needs_review": False,
        "learning_objective": f"The learner can explain {title}.",
        "type": "concept",
        "difficulty_weight": 2,
        "estimated_time_min": 8,
        "common_misconceptions": [],
        "source_chunk_ids": [f"chunk_{tid}"],
    }


def topic(tid, title, root, depth, parent, children):
    return {
        "temp_id": tid,
        "title": title,
        "summary": "",
        "depth": depth,
        "root": root,
        "parent_temp_id": parent,
        "is_atomic": False,
        "needs_review": False,
        "children": children,
    }


def sample_tree():
    a1 = atom("a1", "Introduction", "Chapter 1", 1, "r1")
    a2 = atom("a2", "Core detail", "Chapter 1", 2, "t1")
    t1 = topic("t1", "Core idea", "Chapter 1", 1, "r1", [a2])
    r1 = topic("r1", "Chapter 1", "Chapter 1", 0, None, [a1, t1])
    r2 = atom("r2", "Chapter 2", "Chapter 2", 0, None)
    return [r1, r2]


def test_tree_walk_is_depth_first_document_order():
    steps = linear.steps_from_tree(sample_tree())
    assert [s.title for s in steps] == [
        "Chapter 1", "Introduction", "Core idea", "Core detail", "Chapter 2",
    ]
    assert [s.position for s in steps] == [1, 2, 3, 4, 5]
    assert [s.kind for s in steps] == ["topic", "atom", "topic", "atom", "atom"]
    assert [s.depth for s in steps] == [0, 1, 1, 2, 0]
    assert [s.root for s in steps] == ["Chapter 1"] * 4 + ["Chapter 2"]


def test_atoms_get_stable_node_ids_topics_do_not():
    steps = linear.steps_from_tree(sample_tree())
    by_title = {s.title: s for s in steps}
    assert by_title["Chapter 1"].node_id is None
    assert by_title["Core idea"].node_id is None
    assert by_title["Introduction"].node_id.startswith("n_")
    assert by_title["Core detail"].node_id.startswith("n_")
    assert by_title["Chapter 2"].node_id.startswith("n_")


def test_parent_titles_track_the_tree():
    steps = linear.steps_from_tree(sample_tree())
    by_title = {s.title: s for s in steps}
    assert by_title["Chapter 1"].parent_title is None
    assert by_title["Introduction"].parent_title == "Chapter 1"
    assert by_title["Core idea"].parent_title == "Chapter 1"
    assert by_title["Core detail"].parent_title == "Core idea"


def test_atoms_are_merged_into_tree_nodes_by_temp_id():
    tree = sample_tree()
    # simulate a tree checkpoint saved before metadata existed
    for node in (tree[0]["children"][0], tree[1]):
        node.pop("learning_objective", None)
        node.pop("source_chunk_ids", None)
    atoms = [atom("a1", "Introduction", "Chapter 1", 1, "r1"),
             atom("r2", "Chapter 2", "Chapter 2", 0, None)]
    steps = linear.build_reading_path(tree=tree, atoms=atoms)
    by_title = {s.title: s for s in steps}
    assert by_title["Introduction"].learning_objective
    assert by_title["Introduction"].source_chunk_ids == ("chunk_a1",)
    assert by_title["Chapter 2"].learning_objective


def test_atoms_fallback_keeps_list_order():
    atoms = [
        atom("a1", "First", "Chapter 1", 1, "r1"),
        atom("a2", "Second", "Chapter 1", 1, "r1"),
    ]
    steps = linear.steps_from_atoms(atoms)
    assert [s.title for s in steps] == ["First", "Second"]
    assert [s.position for s in steps] == [1, 2]
    assert all(s.kind == "atom" for s in steps)


def test_build_requires_a_source():
    try:
        linear.build_reading_path()
    except ValueError as exc:
        assert "provide tree" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_run_writes_json_and_csv(tmp_path):
    tree_path = tmp_path / "tree.json"
    atoms_path = tmp_path / "atoms.json"
    tree_path.write_text(json.dumps(sample_tree()), encoding="utf-8")
    atoms_path.write_text(json.dumps([atom("a1", "Introduction", "Chapter 1", 1, "r1")]),
                          encoding="utf-8")
    json_path = tmp_path / "reading_path.json"
    csv_path = tmp_path / "reading_path.csv"

    steps = linear.run(tree_path=tree_path, atoms_path=atoms_path,
                       json_path=json_path, csv_path=csv_path)

    assert len(steps) == 5
    saved = json.loads(json_path.read_text(encoding="utf-8"))
    assert [row["title"] for row in saved] == [s.title for s in steps]
    assert saved[1]["source_chunk_ids"] == ["chunk_a1"]

    with csv_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == list(linear.CSV_FIELDS)
    assert [row["position"] for row in rows] == ["1", "2", "3", "4", "5"]
    assert rows[1]["source_chunk_ids"] == "chunk_a1"
