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
    (:Course     {course_id, name, kind, graph_version, schema_version})
    (:GraphVersion {version, status, course, kind, notes, created_at, frozen_at,
                    schema_version, n_atoms, n_topics, n_sections, ...})
    (:Topic      {graph_version, title, order, summary, atom_count,
                  total_time_min, avg_difficulty})            -- one per syllabus chapter
    (:Section    {graph_version, section_id, title, depth, order, summary,
                  atom_count, total_time_min, avg_difficulty}) -- intermediate headings
    (:Atom       {node_id, graph_version, title, learning_objective, type,
                  difficulty_weight, estimated_time_min, needs_review,
                  misconceptions, source_ref, parent_topic,
                  in_degree, out_degree, learning_stage, is_foundational,
                  is_terminal, related_degree, chunk_count})
    (:Misconception {graph_version, misconception_id, description})
    (:SourceChunk {graph_version, chunk_id, page})

    (:Course)-[:HAS_VERSION]->(:GraphVersion)
    (:Course)-[:HAS_TOPIC]->(:Topic)
    (:Topic)-[:HAS_SECTION]->(:Section)
    (:Section)-[:HAS_SECTION]->(:Section)
    (:Atom)-[:PART_OF]->(:Topic)
    (:Atom)-[:PART_OF]->(:Section)
    (:Atom)-[:IN_TOPIC]->(:Topic)
    (:Atom)-[:PREREQUISITE_OF {confidence, rationale, origin, weight}]->(:Atom)
    (:Atom)-[:RELATED_TO {score, reason, symmetric}]->(:Atom)
    (:Atom)-[:CONTRASTS_WITH {score, reason}]->(:Atom)
    (:Atom)-[:HAS_MISCONCEPTION]->(:Misconception)
    (:Atom)-[:GROUNDED_IN {page}]->(:SourceChunk)

``node_id`` is the stable hash of normalized learning objective + sorted source
chunks (see ``freeze.node_id_for``); ``source_ref`` keeps the chunk ids so every
atom stays traceable back into ``book_chunks``.

The server must be Neo4j 5 or newer (composite uniqueness constraints and
count subqueries are used). Configuration comes from the environment (the
project's ``.env`` is honoured via python-dotenv):

    NEO4J_URI       default bolt://localhost:7687
    NEO4J_USERNAME  default neo4j
    NEO4J_PASSWORD  default password
    NEO4J_DATABASE  default neo4j
"""
from __future__ import annotations

import os
from collections import Counter
from contextlib import contextmanager
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

DEFAULT_URI = "bolt://localhost:7687"
DEFAULT_USERNAME = "neo4j"
DEFAULT_PASSWORD = "password"
DEFAULT_DATABASE = "neo4j"


class GraphStoreError(RuntimeError):
    """A graph was rejected before anything was written (mirrors the freeze gate)."""


# ----------------------------- connection -----------------------------

def settings() -> dict:
    """Connection settings from the environment, with local-dev defaults."""
    return {
        "uri": os.getenv("NEO4J_URI"),
        "username": os.getenv("NEO4J_USERNAME"),
        "password": os.getenv("NEO4J_PASSWORD"),
        "database": os.getenv("NEO4J_DATABASE"),
    }


def _short(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


def connect():
    """A driver with verified connectivity (the neo4j import stays lazy: unit
    tests run without the driver installed)."""
    from neo4j import GraphDatabase

    config = settings()
    try:
        driver = GraphDatabase.driver(config["uri"], auth=(config["username"], config["password"]))
    except Exception as exc:
        raise GraphStoreError(
            f"Invalid Neo4j configuration ({_short(exc)}). Set NEO4J_URI, NEO4J_USERNAME "
            "and NEO4J_PASSWORD in the project .env."
        ) from exc
    try:
        driver.verify_connectivity()
    except Exception as exc:
        driver.close()
        raise GraphStoreError(
            f"Could not connect to Neo4j at {config['uri']} as {config['username']!r}: "
            f"{_short(exc)} Set NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD (and "
            "NEO4J_DATABASE) in the project .env and make sure the server is running."
        ) from exc
    return driver


@contextmanager
def open_session(database: Optional[str] = None):
    """Context manager: one verified driver and one session, closed on exit."""
    driver = connect()
    try:
        with driver.session(database=database or settings()["database"]) as session:
            yield session
    finally:
        driver.close()


# ----------------------------- schema -----------------------------

CONSTRAINTS = (
    "CREATE CONSTRAINT graph_version_unique IF NOT EXISTS "
    "FOR (g:GraphVersion) REQUIRE g.version IS UNIQUE",
    "CREATE CONSTRAINT atom_identity IF NOT EXISTS "
    "FOR (a:Atom) REQUIRE (a.node_id, a.graph_version) IS UNIQUE",
    "CREATE CONSTRAINT topic_identity IF NOT EXISTS "
    "FOR (t:Topic) REQUIRE (t.graph_version, t.title) IS UNIQUE",
)

EXTRA_CONSTRAINTS = (
    "CREATE CONSTRAINT course_unique IF NOT EXISTS "
    "FOR (c:Course) REQUIRE c.course_id IS UNIQUE",
    "CREATE CONSTRAINT section_identity IF NOT EXISTS "
    "FOR (s:Section) REQUIRE (s.graph_version, s.section_id) IS UNIQUE",
    "CREATE CONSTRAINT misconception_identity IF NOT EXISTS "
    "FOR (m:Misconception) REQUIRE (m.graph_version, m.misconception_id) IS UNIQUE",
    "CREATE CONSTRAINT source_chunk_unique IF NOT EXISTS "
    "FOR (c:SourceChunk) REQUIRE (c.graph_version, c.chunk_id) IS UNIQUE",
)

INDEXES = (
    "CREATE INDEX atom_version IF NOT EXISTS FOR (a:Atom) ON (a.graph_version)",
    "CREATE INDEX topic_version IF NOT EXISTS FOR (t:Topic) ON (t.graph_version)",
    "CREATE INDEX section_version IF NOT EXISTS FOR (s:Section) ON (s.graph_version)",
)


def ensure_constraints(session) -> None:
    """Idempotent uniqueness constraints and lookup indexes for every label."""
    for cypher in CONSTRAINTS + EXTRA_CONSTRAINTS + INDEXES:
        session.run(cypher)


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
          count { MATCH (:Section) } AS sections,
          count { MATCH (:Atom) } AS atoms,
          count { MATCH (:Misconception) } AS misconceptions,
          count { MATCH (:SourceChunk) } AS chunks,
          count { MATCH ()-[r:PREREQUISITE_OF]->() } AS edges,
          count { MATCH ()-[r:RELATED_TO]->() } AS related,
          count { MATCH ()-[r:CONTRASTS_WITH]->() } AS contrasts
        """
    ).single()
    if record is None:
        return {"versions": 0, "topics": 0, "sections": 0, "atoms": 0,
                "misconceptions": 0, "chunks": 0, "edges": 0, "related": 0,
                "contrasts": 0}
    return {key: int(record[key]) for key in (
        "versions", "topics", "sections", "atoms", "misconceptions", "chunks",
        "edges", "related", "contrasts")}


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


def _reject_invalid_kg(kg: dict, node_ids: set[str]) -> None:
    """Every rich-ontology reference must point at an atom in this version.

    A dangling reference would make the Cypher MATCH silently drop the
    relationship, leaving the stored graph smaller than its own statistics.
    """
    dangling: list[str] = []
    for key in ("related", "contrasts"):
        for e in kg.get(key, []):
            if e["from_id"] not in node_ids or e["to_id"] not in node_ids:
                dangling.append(f"{key}: {e['from_id']} -> {e['to_id']}")
    for key in ("part_of_topics", "part_of_sections", "grounded_in", "has_misconception"):
        for e in kg.get(key, []):
            if e["node_id"] not in node_ids:
                dangling.append(f"{key}: {e['node_id']}")
    if dangling:
        raise GraphStoreError(
            f"rich graph references atoms missing from this version "
            f"({len(dangling)}): {dangling[:5]}"
        )


def store_graph(session, node_rows: list[dict], edge_rows: list[dict], version: int,
                course: str = "", kind: str = "", notes: str = "",
                kg: Optional[dict] = None) -> dict:
    """Insert and freeze one graph version in a single transaction.

    ``node_rows`` / ``edge_rows`` are the dicts built by ``freeze.build_node_rows`` /
    ``freeze.build_edge_rows`` **for this version**. Any failure (existing version,
    duplicate node, dangling edge endpoint, self-loop) raises before or during the
    transaction and leaves the database untouched, exactly like the previous SQL
    publish.

    ``kg`` is the optional rich ontology payload from
    ``knowledge_graph.build_knowledge_graph``. When present the same transaction
    also writes the Course/Section/Misconception/SourceChunk nodes, the
    PART_OF/RELATED_TO/CONTRASTS_WITH/GROUNDED_IN/HAS_MISCONCEPTION
    relationships and the per-atom graph analytics — turning the flat atom set
    into a complete knowledge graph.
    """
    _reject_invalid(node_rows, edge_rows, version)
    if kg is not None:
        _reject_invalid_kg(kg, {r["node_id"] for r in node_rows})
    ensure_constraints(session)
    session.execute_write(_store_graph_tx, node_rows, edge_rows, version,
                          course, kind, notes, kg)
    topics = {r["parent_topic"] for r in node_rows if r.get("parent_topic")}
    result = {
        "version": version,
        "n_nodes": len(node_rows),
        "n_edges": len(edge_rows),
        "n_topics": len(topics),
    }
    if kg is not None:
        result.update(kg.get("stats", {}))
    return result


def _store_graph_tx(tx, node_rows: list[dict], edge_rows: list[dict], version: int,
                    course: str, kind: str, notes: str, kg: Optional[dict] = None) -> None:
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
                      g.notes = $notes
        """,
        version=version, course=course, kind=kind, notes=notes,
    )

    topics = sorted({r["parent_topic"] for r in node_rows if r.get("parent_topic")})
    tx.run(
        """
        MATCH (g:GraphVersion {version: $version})
        UNWIND $topics AS title
        MERGE (t:Topic {graph_version: $version, title: title})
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
            n.parent_topic = a.parent_topic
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
            r.weight = e.weight,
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

    if kg is not None:
        _store_rich_graph(tx, kg, version)

    tx.run(
        """
        MATCH (g:GraphVersion {version: $version})
        SET g.status = 'frozen', g.frozen_at = datetime()
        """,
        version=version,
    )


def _store_rich_graph(tx, kg: dict, version: int) -> None:
    """Write the typed ontology that turns atoms into a real knowledge graph.

    Runs inside the same transaction as the base publish, so a version is either
    fully rich or not stored at all.
    """
    course = kg.get("course") or {}
    stats = kg.get("stats") or {}
    course_id = course.get("course_id", f"course-v{version}")

    # Course + version membership.
    tx.run(
        """
        MERGE (c:Course {course_id: $course_id})
        SET c.name = $name, c.kind = $kind, c.schema_version = $schema_version
        WITH c
        MATCH (g:GraphVersion {version: $version})
        SET g.course_id = $course_id, g.schema_version = $schema_version
        MERGE (c)-[:HAS_VERSION]->(g)
        """,
        course_id=course_id,
        name=course.get("name", ""),
        kind=course.get("kind", ""),
        schema_version=kg.get("schema_version", ""),
        version=version,
    )

    # Topic properties and course membership.
    tx.run(
        """
        UNWIND $topics AS t
        MATCH (tp:Topic {graph_version: $version, title: t.title})
        SET tp.order = t.order,
            tp.summary = t.summary,
            tp.atom_count = t.atom_count,
            tp.total_time_min = t.total_time_min,
            tp.avg_difficulty = t.avg_difficulty
        WITH tp
        MATCH (c:Course {course_id: $course_id})
        MERGE (c)-[:HAS_TOPIC]->(tp)
        """,
        topics=kg.get("topics", []),
        version=version,
        course_id=course_id,
    )

    # Sections (intermediate headings) + topic membership.
    tx.run(
        """
        UNWIND $sections AS s
        MERGE (sec:Section {graph_version: $version, section_id: s.section_id})
        SET sec.title = s.title,
            sec.root = s.root,
            sec.depth = s.depth,
            sec.order = s.order,
            sec.summary = s.summary,
            sec.atom_count = s.atom_count,
            sec.total_time_min = s.total_time_min,
            sec.avg_difficulty = s.avg_difficulty
        WITH sec, s
        MATCH (tp:Topic {graph_version: $version, title: s.root})
        MERGE (tp)-[:HAS_SECTION]->(sec)
        """,
        sections=kg.get("sections", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $links AS l
        MATCH (parent:Section {graph_version: $version, section_id: l.parent_id})
        MATCH (child:Section {graph_version: $version, section_id: l.child_id})
        MERGE (parent)-[:HAS_SECTION]->(child)
        """,
        links=kg.get("section_links", []),
        version=version,
    )

    # Atom membership in the hierarchy.
    tx.run(
        """
        UNWIND $links AS p
        MATCH (a:Atom {node_id: p.node_id, graph_version: $version})
        MATCH (tp:Topic {graph_version: $version, title: p.topic_title})
        MERGE (a)-[:PART_OF]->(tp)
        """,
        links=kg.get("part_of_topics", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $links AS p
        MATCH (a:Atom {node_id: p.node_id, graph_version: $version})
        MATCH (sec:Section {graph_version: $version, section_id: p.section_id})
        MERGE (a)-[:PART_OF]->(sec)
        """,
        links=kg.get("part_of_sections", []),
        version=version,
    )

    # Per-atom graph analytics.
    tx.run(
        """
        UNWIND $rows AS a
        MATCH (n:Atom {node_id: a.node_id, graph_version: $version})
        SET n.in_degree = a.in_degree,
            n.out_degree = a.out_degree,
            n.learning_stage = a.learning_stage,
            n.is_foundational = a.is_foundational,
            n.is_terminal = a.is_terminal,
            n.related_degree = a.related_degree,
            n.chunk_count = a.chunk_count
        """,
        rows=kg.get("atom_analytics", []),
        version=version,
    )

    # Derived semantic relationships.
    tx.run(
        """
        UNWIND $edges AS e
        MATCH (u:Atom {node_id: e.from_id, graph_version: $version})
        MATCH (v:Atom {node_id: e.to_id, graph_version: $version})
        MERGE (u)-[r:RELATED_TO]->(v)
        SET r.score = e.score, r.reason = e.reason, r.symmetric = true
        """,
        edges=kg.get("related", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $edges AS e
        MATCH (u:Atom {node_id: e.from_id, graph_version: $version})
        MATCH (v:Atom {node_id: e.to_id, graph_version: $version})
        MERGE (u)-[r:CONTRASTS_WITH]->(v)
        SET r.score = e.score, r.reason = e.reason
        """,
        edges=kg.get("contrasts", []),
        version=version,
    )

    # Provenance and misconceptions as first-class nodes.
    tx.run(
        """
        UNWIND $chunks AS c
        MERGE (sc:SourceChunk {graph_version: $version, chunk_id: c.chunk_id})
        SET sc.page = coalesce(c.page, sc.page)
        """,
        chunks=kg.get("chunks", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $links AS g
        MATCH (a:Atom {node_id: g.node_id, graph_version: $version})
        MATCH (sc:SourceChunk {graph_version: $version, chunk_id: g.chunk_id})
        MERGE (a)-[:GROUNDED_IN]->(sc)
        """,
        links=kg.get("grounded_in", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $items AS m
        MERGE (mc:Misconception {graph_version: $version,
                                 misconception_id: m.misconception_id})
        SET mc.description = m.description
        """,
        items=kg.get("misconceptions", []),
        version=version,
    )
    tx.run(
        """
        UNWIND $links AS h
        MATCH (a:Atom {node_id: h.node_id, graph_version: $version})
        MATCH (mc:Misconception {graph_version: $version,
                                 misconception_id: h.misconception_id})
        MERGE (a)-[:HAS_MISCONCEPTION]->(mc)
        """,
        links=kg.get("has_misconception", []),
        version=version,
    )

    # Version-level summary properties.
    tx.run(
        """
        MATCH (g:GraphVersion {version: $version})
        SET g.schema_version = $schema_version,
            g.n_atoms = $n_atoms,
            g.n_topics = $n_topics,
            g.n_sections = $n_sections,
            g.n_prerequisite_edges = $n_prerequisite_edges,
            g.n_related_edges = $n_related_edges,
            g.n_contrast_edges = $n_contrast_edges,
            g.n_misconceptions = $n_misconceptions,
            g.n_source_chunks = $n_source_chunks,
            g.n_foundational = $n_foundational,
            g.n_terminal = $n_terminal,
            g.max_learning_stage = $max_learning_stage
        """,
        version=version,
        schema_version=kg.get("schema_version", ""),
        n_atoms=stats.get("n_atoms", 0),
        n_topics=stats.get("n_topics", 0),
        n_sections=stats.get("n_sections", 0),
        n_prerequisite_edges=stats.get("n_prerequisite_edges", 0),
        n_related_edges=stats.get("n_related_edges", 0),
        n_contrast_edges=stats.get("n_contrast_edges", 0),
        n_misconceptions=stats.get("n_misconceptions", 0),
        n_source_chunks=stats.get("n_source_chunks", 0),
        n_foundational=stats.get("n_foundational", 0),
        n_terminal=stats.get("n_terminal", 0),
        max_learning_stage=stats.get("max_learning_stage", 0),
    )
