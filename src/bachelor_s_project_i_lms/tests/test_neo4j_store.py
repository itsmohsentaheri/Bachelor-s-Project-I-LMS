"""Tests for the Neo4j knowledge-graph store (fake session, no server needed)."""
import pytest

from bachelor_s_project_i_lms.graph import neo4j_store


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


class _FakeTx:
    def __init__(self):
        self.calls = []

    def run(self, query, **params):
        self.calls.append((query, params))
        return _Result(None)


class _FakeSession:
    """execute_write(work, *args) with an edge-count hook: the transaction's
    final consistency check needs to see how many edges were requested."""

    def __init__(self):
        self.tx = _FakeTx()
        self.runs = []

    def run(self, query, **params):
        self.runs.append((query, params))
        if "coalesce(max(g.version)" in query:
            return _Result(_Record({"next": 4}))
        if "count { MATCH" in query:
            return _Result(_Record({
                "versions": 3, "topics": 6, "sections": 0, "atoms": 40,
                "misconceptions": 0, "chunks": 0, "edges": 51,
                "related": 0, "contrasts": 0,
            }))
        return _Result(None)

    def execute_write(self, work, *args):
        def run_with_edge_count(tx, node_rows, edge_rows, version, course, kind,
                                notes, kg=None):
            original_run = tx.run

            def run(query, **params):
                if "RETURN count(r)" in query:
                    return _Result(_Record({"n": len(edge_rows)}))
                return original_run(query, **params)

            tx.run = run
            return work(tx, node_rows, edge_rows, version, course, kind, notes, kg)

        return run_with_edge_count(self.tx, *args)


def node(node_id, parent="Ch 1", version=1):
    return {
        "node_id": node_id,
        "graph_version": version,
        "title": f"node {node_id}",
        "learning_objective": "explain it",
        "type": "concept",
        "difficulty_weight": 2,
        "estimated_time_min": 8,
        "source_ref": [f"{node_id}_chunk"],
        "misconceptions": "[]",
        "needs_review": False,
        "parent_topic": parent,
    }


def edge(u, v, version=1):
    return {
        "graph_version": version,
        "from_id": u,
        "to_id": v,
        "confidence": 0.8,
        "rationale": "test",
        "origin": "local",
    }


# ----------------------------- schema -----------------------------

def test_ensure_constraints_is_idempotent_cypher():
    session = _FakeSession()
    neo4j_store.ensure_constraints(session)
    queries = [q for q, _ in session.runs]
    assert len(queries) == len(neo4j_store.CONSTRAINTS + neo4j_store.EXTRA_CONSTRAINTS
                             + neo4j_store.INDEXES)
    assert all("IF NOT EXISTS" in q for q in queries)
    assert any("REQUIRE g.version IS UNIQUE" in q for q in queries)
    assert any("REQUIRE (a.node_id, a.graph_version) IS UNIQUE" in q for q in queries)
    assert any("REQUIRE (t.graph_version, t.title) IS UNIQUE" in q for q in queries)
    assert any("REQUIRE c.course_id IS UNIQUE" in q for q in queries)
    assert any("REQUIRE (s.graph_version, s.section_id) IS UNIQUE" in q for q in queries)
    assert any("REQUIRE (c.graph_version, c.chunk_id) IS UNIQUE" in q for q in queries)
    assert any(q.startswith("CREATE INDEX") for q in queries)


# ----------------------------- reading -----------------------------

def test_next_version_and_status_of():
    session = _FakeSession()
    assert neo4j_store.next_version(session) == 4
    assert neo4j_store.status_of(session, 1) is None
    assert any("coalesce(max(g.version), 0) + 1" in q for q, _ in session.runs)


def test_graph_stats_counts_every_label():
    session = _FakeSession()
    stats = neo4j_store.graph_stats(session)
    assert stats == {"versions": 3, "topics": 6, "sections": 0, "atoms": 40,
                     "misconceptions": 0, "chunks": 0, "edges": 51,
                     "related": 0, "contrasts": 0}


# ----------------------------- writing -----------------------------

def test_store_graph_writes_version_topics_atoms_edges():
    session = _FakeSession()
    out = neo4j_store.store_graph(
        session, [node("n_1"), node("n_2", parent="Ch 2")],
        [edge("n_1", "n_2")], version=1, course="Computer Networks",
        kind="textbook", notes="run 1",
    )
    assert out == {"version": 1, "n_nodes": 2, "n_edges": 1, "n_topics": 2}

    queries = [q for q, _ in session.tx.calls]
    assert queries[0].startswith("MATCH (g:GraphVersion")  # existing check first
    assert any("MERGE (g:GraphVersion" in q for q in queries)
    topic_query, topic_params = next(c for c in session.tx.calls if "MERGE (t:Topic" in c[0])
    assert topic_params["topics"] == ["Ch 1", "Ch 2"]
    atom_query, atom_params = next(c for c in session.tx.calls if "MERGE (n:Atom" in c[0])
    assert {r["node_id"] for r in atom_params["atoms"]} == {"n_1", "n_2"}
    assert "IN_TOPIC" in atom_query
    edge_query, edge_params = next(c for c in session.tx.calls if "PREREQUISITE_OF" in c[0])
    assert edge_params["edges"][0]["from_id"] == "n_1"
    version_params = next(p for q, p in session.tx.calls if "MERGE (g:GraphVersion" in q)
    assert version_params["course"] == "Computer Networks"
    assert version_params["kind"] == "textbook"
    assert queries[-1].__contains__("status = 'frozen'")  # freeze is the final write


def test_store_graph_rejects_duplicate_node_ids():
    session = _FakeSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="duplicate node_id"):
        neo4j_store.store_graph(session, [node("n_1"), node("n_1")], [], version=1)
    assert session.tx.calls == []  # nothing ran


def test_store_graph_rejects_dangling_edge_endpoint():
    session = _FakeSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="edge endpoints missing"):
        neo4j_store.store_graph(session, [node("n_1")], [edge("n_1", "n_9")], version=1)


def test_store_graph_rejects_self_loop():
    session = _FakeSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="self-loop"):
        neo4j_store.store_graph(session, [node("n_1")], [edge("n_1", "n_1")], version=1)


def test_store_graph_rejects_parallel_edges():
    session = _FakeSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="duplicate edges"):
        neo4j_store.store_graph(
            session, [node("n_1"), node("n_2")],
            [edge("n_1", "n_2"), edge("n_1", "n_2")], version=1,
        )


def test_store_graph_rejects_rows_built_for_another_version():
    # rows carry their own graph_version; mixing versions would silently
    # attach the edges to another version's atoms — refuse it up front
    session = _FakeSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="graph_version 1, not 2"):
        neo4j_store.store_graph(
            session, [node("n_1", version=1)], [], version=2,
        )


def test_store_graph_rejects_edge_count_mismatch():
    class _DroppingSession(_FakeSession):
        # simulates a server where an edge silently did not attach
        def execute_write(self, work, *args):
            def run(tx, node_rows, edge_rows, version, course, kind, notes, kg=None):
                original_run = tx.run

                def run_with_drop(query, **params):
                    if "RETURN count(r)" in query:
                        return _Result(_Record({"n": len(edge_rows) - 1}))
                    return original_run(query, **params)

                tx.run = run_with_drop
                return work(tx, node_rows, edge_rows, version, course, kind, notes, kg)

            return run(self.tx, *args)

    session = _DroppingSession()
    with pytest.raises(neo4j_store.GraphStoreError, match="edge count mismatch"):
        neo4j_store.store_graph(
            session, [node("n_1"), node("n_2")], [edge("n_1", "n_2")], version=1
        )


# ----------------------------- settings -----------------------------

def test_settings_read_env_with_defaults(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.setenv("NEO4J_PASSWORD", "s3cret")
    config = neo4j_store.settings()
    assert config["uri"] == "bolt://localhost:7687"
    assert config["username"] == "neo4j"
    assert config["password"] == "s3cret"
    assert config["database"] == "neo4j"
