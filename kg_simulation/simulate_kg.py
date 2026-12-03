"""Reference implementation of the saved knowledge-graph Neo4j simulation.

Reproduces the deterministic tail of the pipeline against real checkpoint data
without PostgreSQL, embeddings, an LLM, or a live Neo4j server. Run with the
project virtualenv from the repo root:

    .venv/bin/python kg_simulation/simulate_kg.py

The simulation now builds the full typed ontology (course -> chapter -> section
-> atom, prerequisite + related + contrast edges, misconceptions and source
provenance), mirroring ``neo4j_store.store_graph(..., kg=...)``.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, "src")
from bachelor_s_project_i_lms.graph import freeze, neo4j_store  # noqa: E402
from bachelor_s_project_i_lms.graph.knowledge_graph import build_knowledge_graph  # noqa: E402

ROOT = Path("src/bachelor_s_project_i_lms/graph")
OUT = Path("kg_simulation")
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
        self.courses: dict[str, dict] = {}
        self.topics: dict[tuple, dict] = {}
        self.sections: dict[tuple, dict] = {}
        self.atoms: dict[tuple, dict] = {}
        self.misconceptions: dict[tuple, dict] = {}
        self.chunks: dict[tuple, dict] = {}
        self.has_version: set[tuple] = set()
        self.has_topic: set[tuple] = set()
        self.has_section: set[tuple] = set()
        self.part_of: set[tuple] = set()
        self.in_topic: set[tuple] = set()
        self.prereq: dict[tuple, dict] = {}
        self.related: dict[tuple, dict] = {}
        self.contrasts: dict[tuple, dict] = {}
        self.grounded_in: set[tuple] = set()
        self.has_misconception: set[tuple] = set()
        self.constraints: list[str] = []
        self.log: list[tuple[str, dict]] = []

    def run(self, query, **params):
        self.log.append((query, params))
        if "CREATE CONSTRAINT" in query or "CREATE INDEX" in query:
            self.constraints.append(query.strip())
        elif "coalesce(max(g.version)" in query:
            nxt = (max(self.versions) + 1) if self.versions else 1
            return Result(Record({"next": nxt}))
        elif "count { MATCH" in query:
            return Result(Record({
                "versions": len(self.versions), "topics": len(self.topics),
                "sections": len(self.sections), "atoms": len(self.atoms),
                "misconceptions": len(self.misconceptions), "chunks": len(self.chunks),
                "edges": len(self.prereq), "related": len(self.related),
                "contrasts": len(self.contrasts)}))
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
                    "weight": edge.get("weight", edge["confidence"]),
                    "rationale": edge["rationale"],
                    "origin": edge["origin"],
                }
        elif "RETURN count(r) AS n" in query:
            version = params["version"]
            n = sum(1 for (_, _, gv) in self.prereq if gv == version)
            return Result(Record({"n": n}))
        elif "MERGE (c:Course {course_id: $course_id})" in query:
            cid = params["course_id"]
            self.courses[cid] = {
                "course_id": cid, "name": params["name"], "kind": params["kind"],
                "schema_version": params["schema_version"]}
            self.has_version.add((cid, params["version"]))
            self.versions[params["version"]]["course_id"] = cid
            self.versions[params["version"]]["schema_version"] = params["schema_version"]
        elif "MATCH (tp:Topic {graph_version: $version, title: t.title})" in query:
            for t in params["topics"]:
                key = (params["version"], t["title"])
                self.topics.setdefault(key, {"graph_version": params["version"], "title": t["title"]})
                self.topics[key].update({k: v for k, v in t.items() if k not in ("title", "graph_version")})
        elif "MERGE (sec:Section" in query:
            for s in params["sections"]:
                key = (params["version"], s["section_id"])
                self.sections[key] = {k: copy.deepcopy(v) for k, v in s.items()}
                self.has_section.add((params["version"], "Topic", s["root"], s["section_id"]))
        elif "UNWIND $links AS l" in query and "HAS_SECTION" in query:
            for link in params["links"]:
                self.has_section.add((params["version"], "Section", link["parent_id"], link["child_id"]))
        elif "UNWIND $links AS p" in query and "p.topic_title" in query:
            for link in params["links"]:
                self.part_of.add((link["node_id"], params["version"], "Topic", link["topic_title"]))
        elif "UNWIND $links AS p" in query and "p.section_id" in query:
            for link in params["links"]:
                self.part_of.add((link["node_id"], params["version"], "Section", link["section_id"]))
        elif "UNWIND $rows AS a" in query:
            for row in params["rows"]:
                key = (row["node_id"], params["version"])
                if key in self.atoms:
                    self.atoms[key].update({k: v for k, v in row.items()
                                            if k not in ("node_id", "graph_version")})
        elif "MERGE (u)-[r:RELATED_TO]->(v)" in query:
            for edge in params["edges"]:
                self.related[(edge["from_id"], edge["to_id"], params["version"])] = {
                    "score": edge["score"], "reason": edge["reason"], "symmetric": True}
        elif "MERGE (u)-[r:CONTRASTS_WITH]->(v)" in query:
            for edge in params["edges"]:
                self.contrasts[(edge["from_id"], edge["to_id"], params["version"])] = {
                    "score": edge["score"], "reason": edge["reason"]}
        elif "MERGE (sc:SourceChunk" in query:
            for c in params["chunks"]:
                key = (params["version"], c["chunk_id"])
                self.chunks.setdefault(key, {"graph_version": params["version"],
                                             "chunk_id": c["chunk_id"],
                                             "page": c.get("page")})
        elif "UNWIND $links AS g" in query and "GROUNDED_IN" in query:
            for link in params["links"]:
                self.grounded_in.add((link["node_id"], params["version"], link["chunk_id"]))
        elif "MERGE (mc:Misconception" in query:
            for m in params["items"]:
                key = (params["version"], m["misconception_id"])
                self.misconceptions[key] = {"graph_version": params["version"],
                                            "misconception_id": m["misconception_id"],
                                            "description": m["description"]}
        elif "UNWIND $links AS h" in query and "HAS_MISCONCEPTION" in query:
            for link in params["links"]:
                self.has_misconception.add((link["node_id"], params["version"], link["misconception_id"]))
        elif "MATCH (g:GraphVersion {version: $version})" in query and "SET g.schema_version" in query:
            g = self.versions[params["version"]]
            for key, value in params.items():
                if key != "version":
                    g[key] = value
        elif "SET g.status = 'frozen'" in query:
            self.versions[params["version"]]["status"] = "frozen"
        else:
            raise AssertionError("unhandled Cypher: " + query[:100])
        return Result(None)

    def execute_write(self, work, *args):
        return work(self, *args)

    def state(self):
        return {
            "courses": [self.courses[k] for k in sorted(self.courses)],
            "versions": [self.versions[k] for k in sorted(self.versions)],
            "topics": [self.topics[k] for k in sorted(self.topics)],
            "sections": [self.sections[k] for k in sorted(self.sections)],
            "atoms": [self.atoms[k] for k in sorted(self.atoms)],
            "misconceptions": [self.misconceptions[k] for k in sorted(self.misconceptions)],
            "chunks": [self.chunks[k] for k in sorted(self.chunks)],
            "relationships": {
                "HAS_VERSION": [{"course_id": c, "version": v} for (c, v) in sorted(self.has_version)],
                "HAS_TOPIC": [{"graph_version": v, "title": t} for (v, t) in sorted(self.has_topic)],
                "HAS_SECTION": [{"graph_version": v, "parent_kind": k,
                                 "parent": p, "section_id": s}
                                for (v, k, p, s) in sorted(self.has_section)],
                "PART_OF": [{"node_id": n, "graph_version": v, "target_kind": k, "target": t}
                            for (n, v, k, t) in sorted(self.part_of)],
                "IN_TOPIC": [{"node_id": n, "graph_version": v, "title": t}
                             for (n, v, t) in sorted(self.in_topic)],
                "PREREQUISITE_OF": [
                    {"from_id": f, "to_id": t, "graph_version": gv, **self.prereq[(f, t, gv)]}
                    for (f, t, gv) in sorted(self.prereq)],
                "RELATED_TO": [
                    {"from_id": f, "to_id": t, "graph_version": gv, **self.related[(f, t, gv)]}
                    for (f, t, gv) in sorted(self.related)],
                "CONTRASTS_WITH": [
                    {"from_id": f, "to_id": t, "graph_version": gv, **self.contrasts[(f, t, gv)]}
                    for (f, t, gv) in sorted(self.contrasts)],
                "HAS_MISCONCEPTION": [{"node_id": n, "graph_version": v, "misconception_id": m}
                                      for (n, v, m) in sorted(self.has_misconception)],
                "GROUNDED_IN": [{"node_id": n, "graph_version": v, "chunk_id": c}
                                for (n, v, c) in sorted(self.grounded_in)],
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


ATOM_KEYS = ("node_id", "graph_version", "title", "learning_objective", "type",
             "difficulty_weight", "estimated_time_min", "needs_review", "misconceptions",
             "source_ref", "parent_topic")
EDGE_KEYS = ("graph_version", "from_id", "to_id", "confidence", "weight", "rationale", "origin")


def load_cypher(version, node_rows, edge_rows, kg):
    topics = kg["topics"]
    atom_maps = [{k: r[k] for k in ATOM_KEYS} for r in node_rows]
    edge_maps = [{k: e[k] for k in EDGE_KEYS} for e in edge_rows]
    course = kg["course"]
    stats = kg["stats"]
    lines = ["// Auto-generated reproduction of the simulated Neo4j publish.", ""]
    lines += [c.strip() + ";" for c in neo4j_store.CONSTRAINTS + neo4j_store.EXTRA_CONSTRAINTS
              + neo4j_store.INDEXES]
    lines += ["", f"MERGE (g:GraphVersion {{version: {version}}})",
              "ON CREATE SET g.status = 'draft', g.created_at = datetime(),",
              f"  g.course = {cypher_literal(course['name'])}, "
              f"g.kind = {cypher_literal(course['kind'])}, g.notes = '';", ""]
    lines += [f"UNWIND {cypher_literal([{'title': t['title']} for t in topics])} AS t",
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
              "SET r.confidence = e.confidence, r.weight = e.weight,",
              "    r.rationale = e.rationale, r.origin = e.origin;", ""]
    lines += [f"MERGE (c:Course {{course_id: {cypher_literal(course['course_id'])}}})",
              f"SET c.name = {cypher_literal(course['name'])}, c.kind = {cypher_literal(course['kind'])}, "
              f"c.schema_version = {cypher_literal(kg['schema_version'])}",
              f"WITH c MATCH (g:GraphVersion {{version: {version}}})",
              f"SET g.course_id = c.course_id, g.schema_version = {cypher_literal(kg['schema_version'])}",
              "MERGE (c)-[:HAS_VERSION]->(g);", ""]
    lines += [f"UNWIND {cypher_literal(topics)} AS t",
              f"MATCH (tp:Topic {{graph_version: {version}, title: t.title}})",
              "SET tp.order = t.order, tp.summary = t.summary, tp.atom_count = t.atom_count,",
              "    tp.total_time_min = t.total_time_min, tp.avg_difficulty = t.avg_difficulty",
              f"WITH tp MATCH (c:Course {{course_id: {cypher_literal(course['course_id'])}}})",
              "MERGE (c)-[:HAS_TOPIC]->(tp);", ""]
    lines += [f"UNWIND {cypher_literal(kg['sections'])} AS s",
              f"MERGE (sec:Section {{graph_version: {version}, section_id: s.section_id}})",
              "SET sec.title = s.title, sec.root = s.root, sec.depth = s.depth,",
              "    sec.order = s.order, sec.summary = s.summary, sec.atom_count = s.atom_count,",
              "    sec.total_time_min = s.total_time_min, sec.avg_difficulty = s.avg_difficulty",
              f"WITH sec, s MATCH (tp:Topic {{graph_version: {version}, title: s.root}})",
              "MERGE (tp)-[:HAS_SECTION]->(sec);", ""]
    lines += [f"UNWIND {cypher_literal(kg['section_links'])} AS l",
              f"MATCH (parent:Section {{graph_version: {version}, section_id: l.parent_id}})",
              f"MATCH (child:Section {{graph_version: {version}, section_id: l.child_id}})",
              "MERGE (parent)-[:HAS_SECTION]->(child);", ""]
    lines += [f"UNWIND {cypher_literal(kg['part_of_topics'])} AS p",
              f"MATCH (a:Atom {{node_id: p.node_id, graph_version: {version}}})",
              f"MATCH (tp:Topic {{graph_version: {version}, title: p.topic_title}})",
              "MERGE (a)-[:PART_OF]->(tp);", ""]
    lines += [f"UNWIND {cypher_literal(kg['part_of_sections'])} AS p",
              f"MATCH (a:Atom {{node_id: p.node_id, graph_version: {version}}})",
              f"MATCH (sec:Section {{graph_version: {version}, section_id: p.section_id}})",
              "MERGE (a)-[:PART_OF]->(sec);", ""]
    lines += [f"UNWIND {cypher_literal(kg['atom_analytics'])} AS a",
              f"MATCH (n:Atom {{node_id: a.node_id, graph_version: {version}}})",
              "SET n.in_degree = a.in_degree, n.out_degree = a.out_degree,",
              "    n.learning_stage = a.learning_stage, n.is_foundational = a.is_foundational,",
              "    n.is_terminal = a.is_terminal, n.related_degree = a.related_degree,",
              "    n.chunk_count = a.chunk_count;", ""]
    lines += [f"UNWIND {cypher_literal(kg['related'])} AS e",
              f"MATCH (u:Atom {{node_id: e.from_id, graph_version: {version}}})",
              f"MATCH (v:Atom {{node_id: e.to_id, graph_version: {version}}})",
              "MERGE (u)-[r:RELATED_TO]->(v)",
              "SET r.score = e.score, r.reason = e.reason, r.symmetric = true;", ""]
    lines += [f"UNWIND {cypher_literal(kg['contrasts'])} AS e",
              f"MATCH (u:Atom {{node_id: e.from_id, graph_version: {version}}})",
              f"MATCH (v:Atom {{node_id: e.to_id, graph_version: {version}}})",
              "MERGE (u)-[r:CONTRASTS_WITH]->(v)",
              "SET r.score = e.score, r.reason = e.reason;", ""]
    lines += [f"UNWIND {cypher_literal(kg['chunks'])} AS c",
              f"MERGE (sc:SourceChunk {{graph_version: {version}, chunk_id: c.chunk_id}})",
              "SET sc.page = coalesce(c.page, sc.page);", ""]
    lines += [f"UNWIND {cypher_literal(kg['grounded_in'])} AS g",
              f"MATCH (a:Atom {{node_id: g.node_id, graph_version: {version}}})",
              f"MATCH (sc:SourceChunk {{graph_version: {version}, chunk_id: g.chunk_id}})",
              "MERGE (a)-[:GROUNDED_IN]->(sc);", ""]
    lines += [f"UNWIND {cypher_literal(kg['misconceptions'])} AS m",
              f"MERGE (mc:Misconception {{graph_version: {version}, misconception_id: m.misconception_id}})",
              "SET mc.description = m.description;", ""]
    lines += [f"UNWIND {cypher_literal(kg['has_misconception'])} AS h",
              f"MATCH (a:Atom {{node_id: h.node_id, graph_version: {version}}})",
              f"MATCH (mc:Misconception {{graph_version: {version}, misconception_id: h.misconception_id}})",
              "MERGE (a)-[:HAS_MISCONCEPTION]->(mc);", ""]
    lines += [f"MATCH (g:GraphVersion {{version: {version}}})",
              "SET g.schema_version = " + cypher_literal(kg["schema_version"]) + ",",
              "    " + ", ".join(f"g.{k} = {cypher_literal(v)}" for k, v in stats.items()) + ";", ""]
    lines += [f"MATCH (g:GraphVersion {{version: {version}}})",
              "SET g.status = 'frozen', g.frozen_at = datetime();", ""]
    return "\n".join(lines)


def main():
    sim = SimNeo4j()
    summary = {"datasets": [], "neo4j_simulation": "in-memory interpreter of neo4j_store Cypher",
               "schema_version": "2.0",
               "prerequisites_used": "none (no pgvector, no LLM, no live Neo4j)"}
    for course in COURSES:
        ck = ROOT / course / "checkpoints"
        atoms = json.loads((ck / "atoms.json").read_text())
        edges = json.loads((ck / "final_edges.json").read_text())
        tree = json.loads((ck / "tree.json").read_text())
        edges_in = len(edges)
        gate = freeze.check_gate(atoms, edges, chunk_ids=None, tree_roots=None)

        unique_atoms, id_map = freeze.dedupe_atoms(atoms)
        edges = freeze.dedupe_temp_edges(edges, id_map)
        version = neo4j_store.next_version(sim)
        node_rows, _ = freeze.build_node_rows(unique_atoms, version)
        edge_rows = freeze.build_edge_rows(edges, id_map, version)
        kind = "lecture_notes" if "lecture" in course else "textbook"
        kg = build_knowledge_graph(unique_atoms, edges, tree, version,
                                   course=course, kind=kind, id_map=id_map)
        published = neo4j_store.store_graph(
            sim, node_rows, edge_rows, version, course=course, kind=kind, kg=kg)
        stats = neo4j_store.graph_stats(sim)
        status = neo4j_store.status_of(sim, version)

        outdir = OUT / course
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "graph_state.json").write_text(
            json.dumps(sim.state(), indent=2, ensure_ascii=False))
        (outdir / "neo4j_load.cypher").write_text(
            load_cypher(version, node_rows, edge_rows, kg))
        report = {
            "course": course, "graph_version": version, "status": status,
            "schema_version": kg["schema_version"],
            "source": {"atoms": str(ck / "atoms.json"),
                       "final_edges": str(ck / "final_edges.json"),
                       "tree": str(ck / "tree.json")},
            "counts": {
                "atoms_in": len(atoms), "atoms_after_dedupe": len(unique_atoms),
                "atoms_dropped_as_duplicates": len(atoms) - len(unique_atoms),
                "edges_in": edges_in, "edges_after_dedupe": len(edge_rows),
                "topics": published["n_topics"], "stored_atoms": published["n_nodes"],
                "stored_edges": published["n_edges"],
                **{k: v for k, v in kg["stats"].items() if k != "n_atoms"}},
            "gate": gate, "published": published, "simulated_store_stats": stats,
            "node_id_sample": [r["node_id"] for r in node_rows[:3]],
            "cypher_statements_executed": len(sim.log),
        }
        (outdir / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
        summary["datasets"].append({k: report[k] for k in (
            "course", "graph_version", "status", "counts")})
        print(f"{course}: v{version} {status} | atoms {len(atoms)}->{len(unique_atoms)} | "
              f"edges {len(edge_rows)} | topics {published['n_topics']} | "
              f"sections {kg['stats']['n_sections']} | related {kg['stats']['n_related_edges']} | "
              f"contrasts {kg['stats']['n_contrast_edges']}")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
