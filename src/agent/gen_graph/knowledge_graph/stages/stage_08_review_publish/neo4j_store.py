"""Neo4j storage for the generated knowledge graph.

The knowledge graph used to be published into the PostgreSQL ``graph_versions`` /
``nodes`` / ``edges`` tables (Phase 8 freeze). It now lives in Neo4j, where the
graph is a first-class citizen: atoms and their prerequisite edges are stored
and queried with patterns instead of recursive SQL joins.

PostgreSQL keeps what it is good at — the ``book_chunks`` pgvector store that
grounds the generation pipeline, plus the tutor's runtime tables. Only the
generated knowledge graph moves to Neo4j.

Graph model
-----------
    (:GraphVersion {version, status, course, kind, mode, notes, created_at, frozen_at})
    (:Topic      {graph_version, title})                     -- one per syllabus chapter
    (:Atom       {node_id, graph_version, title, learning_objective, type,
                  difficulty_weight, estimated_time_min, needs_review,
                  misconceptions, source_ref, parent_topic})

    (:GraphVersion)-[:HAS_TOPIC]->(:Topic)
    (:Atom)-[:IN_TOPIC]->(:Topic)
    (:Atom)-[:PREREQUISITE_OF {confidence, rationale, origin}]->(:Atom)

``node_id`` is the stable hash of normalized learning objective + sorted source
chunks (see ``freeze.node_id_for``); ``source_ref`` keeps the chunk ids so every
atom stays traceable back into ``book_chunks``.

The server must be Neo4j 5.23 or newer (composite uniqueness constraints,
count subqueries, and scoped CALL subqueries are used). Configuration comes
from the environment (the project's ``.env`` is honoured via python-dotenv):

    NEO4J_URI       default bolt://localhost:7687
    NEO4J_USERNAME  default neo4j
    NEO4J_PASSWORD  required; there is no fallback credential
    NEO4J_DATABASE  default neo4j
"""
from __future__ import annotations

import os
import atexit
import json
import threading
from collections import Counter
from contextlib import contextmanager
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

DEFAULT_URI = "bolt://localhost:7687"
DEFAULT_USERNAME = "neo4j"
DEFAULT_PASSWORD = ""
DEFAULT_DATABASE = "neo4j"
DEFAULT_MAX_CONNECTION_POOL_SIZE = 10
GRAPH_CONNECTION_TIMEOUT_SECONDS = 10
GRAPH_ACQUISITION_TIMEOUT_SECONDS = 10
GRAPH_RETRY_WINDOW_SECONDS = 5


class GraphStoreError(RuntimeError):
    """A graph was rejected before anything was written (mirrors the freeze gate)."""


# ----------------------------- connection -----------------------------

_DRIVER = None
_DRIVER_KEY = None
_DRIVER_LOCK = threading.Lock()

def settings() -> dict:
    """Connection settings from the environment, with local-dev defaults."""
    try:
        max_pool_size = int(os.getenv(
            "NEO4J_MAX_CONNECTION_POOL_SIZE", str(DEFAULT_MAX_CONNECTION_POOL_SIZE)
        ))
    except ValueError as exc:
        raise GraphStoreError("NEO4J_MAX_CONNECTION_POOL_SIZE must be an integer from 1 to 100.") from exc
    if not 1 <= max_pool_size <= 100:
        raise GraphStoreError("NEO4J_MAX_CONNECTION_POOL_SIZE must be an integer from 1 to 100.")
    return {
        "uri": os.getenv("NEO4J_URI", DEFAULT_URI),
        "username": os.getenv("NEO4J_USERNAME", DEFAULT_USERNAME),
        "password": os.getenv("NEO4J_PASSWORD", DEFAULT_PASSWORD),
        "database": os.getenv("NEO4J_DATABASE", DEFAULT_DATABASE),
        "max_connection_pool_size": max_pool_size,
    }


def _short(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


def connect():
    """Return one reusable, lazy driver for this application process."""
    from neo4j import GraphDatabase

    global _DRIVER, _DRIVER_KEY
    config = settings()
    key = (config["uri"], config["username"], config["password"], config["max_connection_pool_size"])
    with _DRIVER_LOCK:
        if _DRIVER is not None and _DRIVER_KEY == key:
            return _DRIVER
        if _DRIVER is not None:
            _DRIVER.close()
            _DRIVER = None
            _DRIVER_KEY = None
        if not config["password"] or config["password"] == "replace-me":
            raise GraphStoreError("NEO4J_PASSWORD is not configured. Set it in the project .env.")
        try:
            _DRIVER = GraphDatabase.driver(
                config["uri"], auth=(config["username"], config["password"]),
                max_connection_pool_size=config["max_connection_pool_size"],
                connection_timeout=GRAPH_CONNECTION_TIMEOUT_SECONDS,
                connection_acquisition_timeout=GRAPH_ACQUISITION_TIMEOUT_SECONDS,
                max_transaction_retry_time=GRAPH_RETRY_WINDOW_SECONDS,
            )
            _DRIVER_KEY = key
        except Exception as exc:
            raise GraphStoreError(
                f"Invalid Neo4j configuration ({_short(exc)}). Set NEO4J_URI, NEO4J_USERNAME "
                "and NEO4J_PASSWORD in the project .env."
            ) from exc
        return _DRIVER


def close_driver() -> None:
    """Close the process-wide driver during orderly application shutdown."""
    global _DRIVER, _DRIVER_KEY
    with _DRIVER_LOCK:
        if _DRIVER is not None:
            _DRIVER.close()
            _DRIVER = None
            _DRIVER_KEY = None


atexit.register(close_driver)


@contextmanager
def open_session(database: Optional[str] = None):
    """Open a short-lived session on the shared process-wide driver."""
    driver = connect()
    with driver.session(database=database or settings()["database"]) as session:
        yield session


# ----------------------------- schema -----------------------------

CONSTRAINTS = (
    "CREATE CONSTRAINT graph_version_unique IF NOT EXISTS "
    "FOR (g:GraphVersion) REQUIRE g.version IS UNIQUE",
    "CREATE CONSTRAINT atom_identity IF NOT EXISTS "
    "FOR (a:Atom) REQUIRE (a.node_id, a.graph_version) IS UNIQUE",
    "CREATE CONSTRAINT topic_identity IF NOT EXISTS "
    "FOR (t:Topic) REQUIRE (t.graph_version, t.title) IS UNIQUE",
)
INDEXES = (
    "CREATE INDEX graph_source_status IF NOT EXISTS "
    "FOR (g:GraphVersion) ON (g.source_id, g.status)",
    "CREATE INDEX atom_graph_version IF NOT EXISTS "
    "FOR (a:Atom) ON (a.graph_version)",
)


def ensure_constraints(session) -> None:
    """Idempotent uniqueness constraints (the graph-side PK equivalent)."""
    for cypher in CONSTRAINTS:
        session.run(cypher)
    ensure_indexes(session)


def ensure_indexes(session) -> None:
    """Indexes used by document and atom reads; safe for existing databases."""
    for cypher in INDEXES:
        session.run(cypher).consume()


# ----------------------------- reading -----------------------------

def status_of(session, version: int) -> Optional[str]:
    """The status of one graph version, or None if it does not exist."""
    record = session.run(
        "MATCH (g:GraphVersion {version: $version}) RETURN g.status AS status",
        version=version,
    ).single()
    return None if record is None else record["status"]


def next_version(session) -> int:
    """max(version) + 1 — the version a fresh publish will use."""
    record = session.run(
        "MATCH (g:GraphVersion) RETURN coalesce(max(g.version), 0) + 1 AS next"
    ).single()
    return int(record["next"]) if record is not None else 1


def graph_stats(session) -> dict:
    """Counts for status lines and diagnostics (Neo4j 5+ count subqueries)."""
    record = session.run(
        """
        RETURN
          count { MATCH (:GraphVersion) } AS versions,
          count { MATCH (:Topic) } AS topics,
          count { MATCH (:Atom) } AS atoms,
          count { MATCH ()-[r:PREREQUISITE_OF]->() } AS edges
        """
    ).single()
    if record is None:
        return {"versions": 0, "topics": 0, "atoms": 0, "edges": 0}
    return {key: int(record[key]) for key in ("versions", "topics", "atoms", "edges")}


def latest_version(session) -> Optional[int]:
    """The newest frozen graph version, or None when nothing is published."""
    record = session.run(
        "MATCH (g:GraphVersion) RETURN max(g.version) AS version"
    ).single()
    if record is None or record["version"] is None:
        return None
    return int(record["version"])


def bind_source_id(session, source_id: str) -> Optional[int]:
    """Bind a legacy frozen graph to its source using its chunk provenance."""
    record = session.run(
        """
        MATCH (g:GraphVersion {status: 'frozen'})
        MATCH (a:Atom {graph_version: g.version})
        WHERE any(chunk_id IN coalesce(a.source_ref, [])
                  WHERE chunk_id STARTS WITH $chunk_prefix)
        WITH g, count(a) AS matching_atoms
        WHERE matching_atoms > 0 AND (g.source_id IS NULL OR g.source_id = $source_id)
        ORDER BY matching_atoms DESC, g.version DESC
        LIMIT 1
        SET g.source_id = $source_id
        RETURN g.version AS version
        """,
        source_id=source_id,
        chunk_prefix=source_id[:16],
    ).single()
    return None if record is None else int(record["version"])


def referenced_chunk_ids(session, *, exclude_version: Optional[int] = None,
                         source_id: Optional[str] = None) -> set[str]:
    """Chunk ids still referenced by other frozen graph versions.

    Used by chunk-store cleanup to avoid removing data an active graph version
    still points at.
    """
    records = session.run(
        """
        MATCH (g:GraphVersion {status: 'frozen'})
        WHERE ($source_id IS NULL OR g.source_id = $source_id)
          AND ($exclude_version IS NULL OR g.version <> $exclude_version)
        MATCH (a:Atom {graph_version: g.version})
        UNWIND coalesce(a.source_ref, []) AS chunk_id
        RETURN DISTINCT chunk_id
        """,
        exclude_version=exclude_version,
        source_id=source_id,
    )
    return {str(record["chunk_id"]) for record in records if record.get("chunk_id")}


def linear_atoms(session, version: int) -> list[dict]:
    """Atoms of one version in table-of-contents order.

    ``toc_order`` is written by ``store_graph``; graphs published before that
    property existed fall back to title order so the call still succeeds.
    """
    records = session.run(
        """
        MATCH (a:Atom {graph_version: $version})
        RETURN a.node_id AS node_id,
               a.title AS title,
               a.learning_objective AS learning_objective,
               a.type AS type,
               a.difficulty_weight AS difficulty_weight,
               a.estimated_time_min AS estimated_time_min,
               a.parent_topic AS root,
               a.source_ref AS source_chunk_ids,
               a.source_passages AS source_passages,
               a.source_coverage AS source_coverage,
               a.source_relevance AS source_relevance,
               a.rejected_source_chunk_ids AS rejected_source_chunk_ids,
               a.source_snapshot_version AS source_snapshot_version,
               a.needs_review AS needs_review,
               a.toc_order AS toc_order
        ORDER BY coalesce(a.toc_order, 2147483647), a.title
        """,
        version=version,
    )
    atoms: list[dict] = []
    for record in records:
        atom = dict(record)
        atom["temp_id"] = atom.get("node_id") or ""
        atom["is_atomic"] = True
        atom["source_chunk_ids"] = list(atom.get("source_chunk_ids") or [])
        raw_passages = atom.get("source_passages")
        if isinstance(raw_passages, str):
            try:
                raw_passages = json.loads(raw_passages) if raw_passages.strip() else []
            except ValueError:
                raw_passages = []
        atom["source_passages"] = raw_passages if isinstance(raw_passages, list) else []
        raw_relevance = atom.get("source_relevance")
        if isinstance(raw_relevance, str):
            try:
                raw_relevance = json.loads(raw_relevance) if raw_relevance.strip() else {}
            except ValueError:
                raw_relevance = {}
        atom["source_relevance"] = raw_relevance if isinstance(raw_relevance, dict) else {}
        atom["rejected_source_chunk_ids"] = list(atom.get("rejected_source_chunk_ids") or [])
        atoms.append(atom)
    return atoms


# ----------------------------- writing -----------------------------

def _reject_invalid(node_rows: list[dict], edge_rows: list[dict], version: int) -> None:
    """The graph-side equivalents of the SQL schema checks: unique node ids,
    no self-loops, known edge endpoints, and rows built for THIS version."""
    wrong_version = sorted({str(r.get("graph_version")) for r in node_rows + edge_rows
                            if r.get("graph_version") != version})
    if wrong_version:
        raise GraphStoreError(
            f"rows were built for graph_version {wrong_version[0]}, not {version} — "
            "rebuild them with freeze.build_node_rows/build_edge_rows for this version"
        )

    duplicates = sorted(nid for nid, count in Counter(r["node_id"] for r in node_rows).items()
                        if count > 1)
    if duplicates:
        raise GraphStoreError(
            f"duplicate node_id in this graph ({len(duplicates)}): {duplicates[:5]} — "
            "two atoms share a learning objective + source set"
        )

    node_ids = {r["node_id"] for r in node_rows}
    unknown = sorted({eid for r in edge_rows for eid in (r["from_id"], r["to_id"])
                      if eid not in node_ids})
    if unknown:
        raise GraphStoreError(
            f"edge endpoints missing from the nodes ({len(unknown)}): {unknown[:5]}"
        )

    self_loops = [r for r in edge_rows if r["from_id"] == r["to_id"]]
    if self_loops:
        raise GraphStoreError(f"self-loop edge rejected: {self_loops[0]['from_id']}")

    pairs = Counter((r["from_id"], r["to_id"]) for r in edge_rows)
    parallel = sorted(f"{u} -> {v}" for (u, v), count in pairs.items() if count > 1)
    if parallel:
        # One relationship per (from, to) pair is the storage key — the old
        # edges table enforced this with its primary key.
        raise GraphStoreError(
            f"duplicate edges between the same pair ({len(parallel)}): {parallel[:5]} — "
            "call freeze.dedupe_edges first"
        )


def store_graph(session, node_rows: list[dict], edge_rows: list[dict], version: int,
                course: str = "", kind: str = "", notes: str = "",
                source_id: Optional[str] = None, mode: str = "") -> dict:
    """Insert and freeze one graph version in a single transaction.

    ``node_rows`` / ``edge_rows`` are the dicts built by ``freeze.build_node_rows`` /
    ``freeze.build_edge_rows`` **for this version**. Any failure (existing version,
    duplicate node, dangling edge endpoint, self-loop) raises before or during the
    transaction and leaves the database untouched, exactly like the previous SQL
    publish.
    """
    _reject_invalid(node_rows, edge_rows, version)
    ensure_constraints(session)
    session.execute_write(_store_graph_tx, node_rows, edge_rows, version,
                          course, kind, notes, source_id, mode)
    topics = {r["parent_topic"] for r in node_rows if r.get("parent_topic")}
    return {
        "version": version,
        "n_nodes": len(node_rows),
        "n_edges": len(edge_rows),
        "n_topics": len(topics),
    }


def store_candidate_edges(session, node_rows: list[dict], edge_rows: list[dict],
                          version: int) -> int:
    """Store prerequisite *candidates* on a graph version without drawing them.

    Knowledge-graph uploads publish the linear graph first (atoms only). The
    prerequisite candidates are kept aside so the onboarding planner can select
    the goal-relevant induced subgraph later; they use a separate relationship
    type and are never exposed as the graph's edges.
    """
    if not edge_rows:
        return 0
    _reject_invalid(node_rows, edge_rows, version)
    session.execute_write(_store_candidate_edges_tx, edge_rows, version)
    return len(edge_rows)


def _store_candidate_edges_tx(tx, edge_rows: list[dict], version: int) -> None:
    tx.run(
        """
        UNWIND $edges AS e
        MATCH (u:Atom {node_id: e.from_id, graph_version: e.graph_version})
        MATCH (v:Atom {node_id: e.to_id, graph_version: e.graph_version})
        MERGE (u)-[r:CANDIDATE_PREREQUISITE_OF]->(v)
        SET r.confidence = e.confidence,
            r.rationale = e.rationale,
            r.origin = e.origin
        """,
        edges=edge_rows,
    )


def _store_graph_tx(tx, node_rows: list[dict], edge_rows: list[dict], version: int,
                    course: str, kind: str, notes: str,
                    source_id: Optional[str], mode: str = "") -> None:
    """The unit of work executed inside one write transaction."""
    existing = tx.run(
        "MATCH (g:GraphVersion {version: $version}) RETURN g.status AS status",
        version=version,
    ).single()
    if existing is not None:
        raise GraphStoreError(
            f"graph_version {version} already exists (status={existing['status']})"
        )

    tx.run(
        """
        MERGE (g:GraphVersion {version: $version})
        ON CREATE SET g.status = 'draft',
                      g.created_at = datetime(),
                      g.course = $course,
                      g.kind = $kind,
                      g.notes = $notes,
                      g.source_id = $source_id,
                      g.mode = $mode
        """,
        version=version, course=course, kind=kind, notes=notes,
        source_id=source_id, mode=mode,
    )

    # Preserve table-of-contents order: first appearance in the document-ordered
    # node rows, not alphabetical order.
    topics: list[str] = []
    seen_topics: set[str] = set()
    for row in node_rows:
        topic = row.get("parent_topic")
        if topic and topic not in seen_topics:
            seen_topics.add(topic)
            topics.append(topic)
    tx.run(
        """
        MATCH (g:GraphVersion {version: $version})
        UNWIND range(0, size($topics) - 1) AS index
        WITH g, $topics[index] AS title, index
        MERGE (t:Topic {graph_version: $version, title: title})
        SET t.toc_order = index
        MERGE (g)-[:HAS_TOPIC]->(t)
        """,
        version=version, topics=topics,
    )

    tx.run(
        """
        UNWIND $atoms AS a
        MERGE (n:Atom {node_id: a.node_id, graph_version: a.graph_version})
        SET n.title = a.title,
            n.learning_objective = a.learning_objective,
            n.type = a.type,
            n.difficulty_weight = a.difficulty_weight,
            n.estimated_time_min = a.estimated_time_min,
            n.needs_review = a.needs_review,
            n.misconceptions = a.misconceptions,
            n.source_ref = a.source_ref,
            n.source_passages = a.source_passages,
            n.related_resources = a.related_resources,
            n.source_coverage = a.source_coverage,
            n.source_relevance = a.source_relevance,
            n.rejected_source_chunk_ids = a.rejected_source_chunk_ids,
            n.source_snapshot_version = a.source_snapshot_version,
            n.parent_topic = a.parent_topic,
            n.toc_order = a.toc_order
        WITH n
        MATCH (t:Topic {graph_version: n.graph_version, title: n.parent_topic})
        MERGE (n)-[:IN_TOPIC]->(t)
        """,
        atoms=node_rows,
    )

    tx.run(
        """
        UNWIND $edges AS e
        MATCH (u:Atom {node_id: e.from_id, graph_version: e.graph_version})
        MATCH (v:Atom {node_id: e.to_id, graph_version: e.graph_version})
        MERGE (u)-[r:PREREQUISITE_OF]->(v)
        SET r.confidence = e.confidence,
            r.rationale = e.rationale,
            r.origin = e.origin
        """,
        edges=edge_rows,
    )

    stored = tx.run(
        """
        MATCH (:Atom {graph_version: $version})-[r:PREREQUISITE_OF]->(:Atom {graph_version: $version})
        RETURN count(r) AS n
        """,
        version=version,
    ).single()
    if stored is None or int(stored["n"]) != len(edge_rows):
        # FK-equivalent: every requested edge must have been attached.
        raise GraphStoreError(
            f"edge count mismatch for graph_version {version}: "
            f"{0 if stored is None else int(stored['n'])} stored, {len(edge_rows)} requested"
        )

    tx.run(
        """
        MATCH (g:GraphVersion {version: $version})
        SET g.status = 'frozen', g.frozen_at = datetime()
        """,
        version=version,
    )
