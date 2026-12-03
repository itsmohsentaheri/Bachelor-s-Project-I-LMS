"""Reference implementation of the saved knowledge-graph Neo4j simulation.

Reproduces the deterministic tail of the pipeline against real checkpoint data
without PostgreSQL, embeddings, an LLM, or a live Neo4j server. Run with the
project virtualenv from the repo root:

    .venv/bin/python src/agent/gen_graph/simulate_kg.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "src/agent/gen_graph")
sys.path.insert(0, "src/data")
from knowledge_graph.graph import freeze, neo4j_store  # noqa: E402

ROOT = Path("src/data/graph_runs")
OUT = Path("src/data/neo4j_simulation")
COURSES = ["pattern-lecture-2", "ai-engineering", "computer-network"]


class Record:
    def __init__(self, data):
        self.data = data

    def __getitem__(self, key):
        return self.data[key]


class Result:
    def __init__(self, row):
        self.row = row

    def single(self):
        return self.row


class SimNeo4j:
    """In-memory interpreter of the Cypher issued by ``neo4j_store``."""

    def __init__(self):
        self.versions: dict[int, dict] = {}
        self.topics: dict[tuple, dict] = {}
        self.atoms: dict[tuple, dict] = {}
        self.has_topic: set[tuple] = set()
        self.in_topic: set[tuple] = set()
        self.prereq: dict[tuple, dict] = {}
        self.constraints: list[str] = []
        self.log: list[tuple[str, dict]] = []

    def run(self, query, **params):
        self.log.append((query, params))
        if "CREATE CONSTRAINT" in query:
            self.constraints.append(query.strip())
        elif "coalesce(max(g.version)" in query:
            nxt = (max(self.versions) + 1) if self.versions else 1
            return Result(Record({"next": nxt}))
        elif "count { MATCH" in query:
            return Result(Record({
                "versions": len(self.versions), "topics": len(self.topics),
                "atoms": len(self.atoms), "edges": len(self.prereq)}))
        elif "RETURN g.status AS status" in query:
            version = params["version"]
            if version not in self.versions:
                return Result(None)
            return Result(Record({"status": self.versions[version]["status"]}))
        elif "MERGE (g:GraphVersion {version: $version})" in query and "ON CREATE SET" in query:
            version = params["version"]
            self.versions.setdefault(version, {
                "version": version, "status": "draft", "course": params["course"],
                "kind": params["kind"], "notes": params["notes"]})
        elif "MERGE (t:Topic" in query:
            version = params["version"]
            for title in params["topics"]:
                self.topics.setdefault((version, title), {"graph_version": version, "title": title})
                self.has_topic.add((version, title))
        elif "MERGE (n:Atom" in query:
            for atom in params["atoms"]:
                key = (atom["node_id"], atom["graph_version"])
                self.atoms[key] = {k: copy.deepcopy(v) for k, v in atom.items()}
                self.in_topic.add((atom["node_id"], atom["graph_version"], atom["parent_topic"]))
        elif "MERGE (u)-[r:PREREQUISITE_OF]->(v)" in query:
            for edge in params["edges"]:
                key = (edge["from_id"], edge["to_id"], edge["graph_version"])
                self.prereq[key] = {
                    "confidence": edge["confidence"],
                    "rationale": edge["rationale"],
                    "origin": edge["origin"],
                }
        elif "RETURN count(r) AS n" in query:
            version = params["version"]
            n = sum(1 for (_, _, gv) in self.prereq if gv == version)
            return Result(Record({"n": n}))
        elif "SET g.status = 'frozen'" in query:
            self.versions[params["version"]]["status"] = "frozen"
        else:
            raise AssertionError("unhandled Cypher: " + query[:80])
        return Result(None)

    def execute_write(self, work, *args):
        return work(self, *args)

    def state(self):
        return {
            "versions": [self.versions[k] for k in sorted(self.versions)],
            "topics": [self.topics[k] for k in sorted(self.topics)],
            "atoms": [self.atoms[k] for k in sorted(self.atoms)],
            "relationships": {
                "HAS_TOPIC": [{"graph_version": v, "title": t}
                              for (v, t) in sorted(self.has_topic)],
                "IN_TOPIC": [{"node_id": n, "graph_version": v, "title": t}
                             for (n, v, t) in sorted(self.in_topic)],
                "PREREQUISITE_OF": [
                    {"from_id": f, "to_id": t, "graph_version": gv, **self.prereq[(f, t, gv)]}
                    for (f, t, gv) in sorted(self.prereq)],
            },
        }


def cypher_literal(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
        return f"'{escaped}'"
    if isinstance(value, list):
        return "[" + ", ".join(cypher_literal(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {cypher_literal(v)}" for k, v in value.items()) + "}"
    raise TypeError(type(value))


def load_cypher(version, node_rows, edge_rows, course, kind, notes):
    topics = sorted({r["parent_topic"] for r in node_rows if r.get("parent_topic")})
    atom_maps = [{k: r[k] for k in (
        "node_id", "graph_version", "title", "learning_objective", "type",
        "difficulty_weight", "estimated_time_min", "needs_review", "misconceptions",
        "source_ref", "parent_topic")} for r in node_rows]
    edge_maps = [{k: e[k] for k in (
        "graph_version", "from_id", "to_id", "confidence", "rationale", "origin")}
        for e in edge_rows]
    lines = ["// Auto-generated reproduction of the simulated Neo4j publish.", ""]
    lines += [c.strip() + ";" for c in neo4j_store.CONSTRAINTS]
    lines += ["", f"MERGE (g:GraphVersion {{version: {version}}})",
              "ON CREATE SET g.status = 'draft', g.created_at = datetime(),",
              f"  g.course = {cypher_literal(course)}, g.kind = {cypher_literal(kind)}, "
              f"g.notes = {cypher_literal(notes)};", ""]
    lines += [f"UNWIND {cypher_literal([{'title': t} for t in topics])} AS t",
              f"MERGE (tp:Topic {{graph_version: {version}, title: t.title}})",
              "MERGE (g)-[:HAS_TOPIC]->(tp);", ""]
    lines += [f"UNWIND {cypher_literal(atom_maps)} AS a",
              "MERGE (n:Atom {node_id: a.node_id, graph_version: a.graph_version})",
              "SET n.title = a.title, n.learning_objective = a.learning_objective,",
              "    n.type = a.type, n.difficulty_weight = a.difficulty_weight,",
              "    n.estimated_time_min = a.estimated_time_min, n.needs_review = a.needs_review,",
              "    n.misconceptions = a.misconceptions, n.source_ref = a.source_ref,",
              "    n.parent_topic = a.parent_topic",
              "WITH n",
              "MATCH (t:Topic {graph_version: n.graph_version, title: n.parent_topic})",
              "MERGE (n)-[:IN_TOPIC]->(t);", ""]
    lines += [f"UNWIND {cypher_literal(edge_maps)} AS e",
              "MATCH (u:Atom {node_id: e.from_id, graph_version: e.graph_version})",
              "MATCH (v:Atom {node_id: e.to_id, graph_version: e.graph_version})",
              "MERGE (u)-[r:PREREQUISITE_OF]->(v)",
              "SET r.confidence = e.confidence, r.rationale = e.rationale, r.origin = e.origin;", ""]
    lines += [f"MATCH (g:GraphVersion {{version: {version}}})",
              "SET g.status = 'frozen', g.frozen_at = datetime();", ""]
    return "\n".join(lines)


def main():
    sim = SimNeo4j()
    summary = {"datasets": [], "neo4j_simulation": "in-memory interpreter of neo4j_store Cypher",
               "prerequisites_used": "none (no pgvector, no LLM, no live Neo4j)"}
    for course in COURSES:
        ck = ROOT / course / "checkpoints"
        atoms = json.loads((ck / "atoms.json").read_text())
        edges = json.loads((ck / "final_edges.json").read_text())
        gate = freeze.check_gate(atoms, edges, chunk_ids=None, tree_roots=None)

        unique_atoms, id_map = freeze.dedupe_atoms(atoms)
        version = neo4j_store.next_version(sim)
        node_rows, _ = freeze.build_node_rows(unique_atoms, version)
        edge_rows = freeze.build_edge_rows(edges, id_map, version)
        edge_rows = freeze.dedupe_edges(
            [e for e in edge_rows if e["from_id"] != e["to_id"]])
        kind = "lecture_notes" if "lecture" in course else "textbook"
        published = neo4j_store.store_graph(
            sim, node_rows, edge_rows, version, course=course, kind=kind)
        stats = neo4j_store.graph_stats(sim)
        status = neo4j_store.status_of(sim, version)

        outdir = OUT / course
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "graph_state.json").write_text(
            json.dumps(sim.state(), indent=2, ensure_ascii=False))
        (outdir / "neo4j_load.cypher").write_text(
            load_cypher(version, node_rows, edge_rows, course, kind, ""))
        report = {
            "course": course, "graph_version": version, "status": status,
            "source": {"atoms": str(ck / "atoms.json"),
                       "final_edges": str(ck / "final_edges.json")},
            "counts": {
                "atoms_in": len(atoms), "atoms_after_dedupe": len(unique_atoms),
                "atoms_dropped_as_duplicates": len(atoms) - len(unique_atoms),
                "edges_in": len(edges), "edges_after_dedupe": len(edge_rows),
                "topics": published["n_topics"], "stored_atoms": published["n_nodes"],
                "stored_edges": published["n_edges"]},
            "gate": gate, "published": published, "simulated_store_stats": stats,
            "node_id_sample": [r["node_id"] for r in node_rows[:3]],
            "cypher_statements_executed": len(sim.log),
        }
        (outdir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
        summary["datasets"].append({k: report[k] for k in (
            "course", "graph_version", "status", "counts")})
        print(f"{course}: v{version} {status} | atoms {len(atoms)}->{len(unique_atoms)} | "
              f"edges {len(edges)}->{len(edge_rows)} | topics {published['n_topics']}")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
