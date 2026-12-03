"""Build a complete, typed knowledge graph from the pipeline's checkpoints.

The pipeline's checkpoints describe three things the flat Neo4j publish used to
throw away:

* the **hierarchy** (course -> chapter -> section -> atom), which lives in
  ``tree.json``;
* **provenance** (``source_chunk_ids``) and **misconceptions** attached to every
  atom;
* the **prerequisite DAG** (``final_edges.json``).

This module turns them into a proper ontology instead of a bag of atoms joined
only by ``PREREQUISITE_OF``:

    (:Course)-[:HAS_VERSION]->(:GraphVersion)
    (:Course)-[:HAS_TOPIC]->(:Topic)
    (:Topic)-[:HAS_SECTION]->(:Section)
    (:Section)-[:HAS_SECTION]->(:Section)
    (:Atom)-[:PART_OF]->(:Topic) / (:Section)
    (:Atom)-[:IN_TOPIC]->(:Topic)
    (:Atom)-[:PREREQUISITE_OF {confidence, rationale, origin, weight}]->(:Atom)
    (:Atom)-[:RELATED_TO {score, reason, symmetric}]->(:Atom)
    (:Atom)-[:CONTRASTS_WITH {score, reason}]->(:Atom)
    (:Atom)-[:HAS_MISCONCEPTION]->(:Misconception)
    (:Atom)-[:GROUNDED_IN {page}]->(:SourceChunk)

Everything here is deterministic and offline: no LLM, database or embedding
call. ``RELATED_TO`` comes from shared provenance (two atoms grounded in the
same passage), ``CONTRASTS_WITH`` from confusable sibling concepts (high title
overlap inside one chapter, no prerequisite between them). Both are capped per
atom so the graph stays readable.
"""
from __future__ import annotations

import re
from collections import defaultdict, deque

SCHEMA_VERSION = "2.0"

RELATED_PER_ATOM = 8
CONTRAST_JACCARD = 0.5
CONTRAST_MIN_SHARED = 2

_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "vs", "versus", "from", "by", "as", "at", "is", "are", "its", "their",
}


# ----------------------------- small helpers -----------------------------

def slug(text: str) -> str:
    """Stable lowercase slug for course ids."""
    value = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return value or "course"


def _tokens(title: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (title or "").lower())
            if t not in _STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _parse_page(chunk_id: str) -> int | None:
    """Chunk ids look like ``chunk_p14_13``; the first number is the page."""
    match = re.search(r"p(\d+)", str(chunk_id))
    return int(match.group(1)) if match else None


def _chunks(atom: dict) -> list[str]:
    return [str(c) for c in (atom.get("source_chunk_ids") or [])]


def _misconceptions(atom: dict) -> list[dict]:
    raw = atom.get("common_misconceptions") or []
    out = []
    for item in raw:
        if isinstance(item, dict) and item.get("id"):
            out.append({"id": str(item["id"]),
                        "description": str(item.get("description", ""))})
    return out


# ----------------------------- prerequisite analytics -----------------------------

def _prereq_analytics(atoms: list[dict], edges: list[dict]) -> dict[str, dict]:
    """In/out degree and the longest-path learning stage of every atom.

    ``learning_stage`` is 0 for foundational atoms (no prerequisite) and grows
    with the longest prerequisite chain that reaches the atom — a natural
    "when in the course should this be taught" ordering.
    """
    ids = [a["temp_id"] for a in atoms]
    known = set(ids)
    out_adj: dict[str, list[str]] = defaultdict(list)
    in_adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        u, v = e["from_temp_id"], e["to_temp_id"]
        if u not in known or v not in known or u == v:
            continue
        out_adj[u].append(v)
        in_adj[v].append(u)

    indegree = {n: len(in_adj[n]) for n in ids}
    queue = deque(sorted(n for n in ids if indegree[n] == 0))
    stage = {n: 0 for n in ids}
    seen = 0
    while queue:
        node = queue.popleft()
        seen += 1
        for nxt in out_adj[node]:
            stage[nxt] = max(stage[nxt], stage[node] + 1)
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if seen != len(ids):
        # A cycle slipped through validation: keep the graph and ignore the
        # ordering contribution of the cyclic remainder rather than crashing.
        pass

    return {
        n: {
            "in_degree": len(in_adj[n]),
            "out_degree": len(out_adj[n]),
            "learning_stage": stage[n],
            "is_foundational": len(in_adj[n]) == 0,
            "is_terminal": len(out_adj[n]) == 0,
        }
        for n in ids
    }


# ----------------------------- derived semantic edges -----------------------------

def _prereq_pairs(edges: list[dict]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for e in edges:
        u, v = e["from_temp_id"], e["to_temp_id"]
        pairs.add((u, v))
        pairs.add((v, u))
    return pairs


def _ordered(x: str, y: str) -> tuple[str, str]:
    return (x, y) if x <= y else (y, x)


def related_edges(atoms: list[dict], edges: list[dict], id_map: dict[str, str]) -> list[dict]:
    """``RELATED_TO`` for atoms grounded in the same source passage.

    Shared provenance is a strong, explainable signal: two atoms that cite the
    same textbook chunk are about the same material even when neither is a
    prerequisite of the other. Pairs already joined by a prerequisite edge are
    skipped (that relationship is stronger), and each atom keeps its best
    ``RELATED_PER_ATOM`` neighbours.
    """
    prereq = _prereq_pairs(edges)
    by_chunk: dict[str, list[str]] = defaultdict(list)
    for atom in atoms:
        for chunk in _chunks(atom):
            by_chunk[chunk].append(atom["temp_id"])

    overlap: dict[tuple[str, str], set[str]] = defaultdict(set)
    for chunk, temp_ids in by_chunk.items():
        unique = sorted(set(temp_ids))
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                if unique[i] == unique[j]:
                    continue
                pair = _ordered(unique[i], unique[j])
                if pair in prereq:
                    continue
                overlap[pair].add(chunk)

    by_temp = {a["temp_id"]: a for a in atoms}
    candidates = []
    for (u, v), shared in overlap.items():
        size_u = max(1, len(_chunks(by_temp[u])))
        size_v = max(1, len(_chunks(by_temp[v])))
        score = round(len(shared) / min(size_u, size_v), 3)
        candidates.append((score, u, v, sorted(shared)))

    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))
    per_atom: dict[str, int] = defaultdict(int)
    kept: list[dict] = []
    for score, u, v, shared in candidates:
        if per_atom[u] >= RELATED_PER_ATOM or per_atom[v] >= RELATED_PER_ATOM:
            continue
        per_atom[u] += 1
        per_atom[v] += 1
        kept.append({
            "from_id": id_map[u],
            "to_id": id_map[v],
            "score": score,
            "reason": f"grounded in the same source passage ({len(shared)} shared chunk(s))",
            "shared_chunks": shared,
        })
    return kept


def contrast_edges(atoms: list[dict], edges: list[dict], id_map: dict[str, str]) -> list[dict]:
    """``CONTRASTS_WITH`` for confusable concepts inside one chapter.

    Two atoms in the same chapter whose titles share most of their content words
    (e.g. "TCP vs. UDP" style pairs) but have no prerequisite between them are
    easy to confuse and worth linking explicitly.
    """
    prereq = _prereq_pairs(edges)
    by_root: dict[str, list[dict]] = defaultdict(list)
    for atom in atoms:
        by_root[atom.get("root", "")].append(atom)

    kept: list[dict] = []
    for members in by_root.values():
        members = sorted(members, key=lambda a: a["temp_id"])
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                if a["temp_id"] == b["temp_id"]:
                    continue
                pair = _ordered(a["temp_id"], b["temp_id"])
                if pair in prereq:
                    continue
                ta, tb = _tokens(a["title"]), _tokens(b["title"])
                shared = ta & tb
                if len(shared) < CONTRAST_MIN_SHARED:
                    continue
                score = _jaccard(ta, tb)
                if score < CONTRAST_JACCARD:
                    continue
                kept.append({
                    "from_id": id_map[pair[0]],
                    "to_id": id_map[pair[1]],
                    "score": round(score, 3),
                    "reason": "confusable concepts in the same chapter "
                              f"(shared terms: {', '.join(sorted(shared))})",
                })
    kept.sort(key=lambda e: (e["from_id"], e["to_id"]))
    return kept


# ----------------------------- hierarchy -----------------------------

def _subtree_atoms(node: dict) -> list[dict]:
    if node.get("is_atomic") or not node.get("children"):
        return [node]
    out: list[dict] = []
    for child in node["children"]:
        out.extend(_subtree_atoms(child))
    return out


def _topic_stats(root: dict, atoms_by_temp: dict[str, dict]) -> dict:
    members = [atoms_by_temp[a["temp_id"]] for a in _subtree_atoms(root)
               if a["temp_id"] in atoms_by_temp]
    times = [m.get("estimated_time_min") for m in members
             if isinstance(m.get("estimated_time_min"), int)]
    difficulties = [m.get("difficulty_weight") for m in members
                    if isinstance(m.get("difficulty_weight"), int)]
    return {
        "atom_count": len(members),
        "total_time_min": sum(times),
        "avg_difficulty": round(sum(difficulties) / len(difficulties), 2) if difficulties else None,
    }


def _hierarchy(tree: list[dict], atoms_by_temp: dict[str, dict], version: int,
               id_map: dict[str, str]) -> dict:
    """Topics (roots), Sections (intermediate nodes) and their links."""
    topics: list[dict] = []
    sections: list[dict] = []
    section_links: list[dict] = []
    part_of_topics: list[dict] = []
    part_of_sections: list[dict] = []

    def walk(node: dict, root_title: str, parent_section: str | None, order: int) -> None:
        is_root = node.get("depth", 0) == 0
        atomic = node.get("is_atomic") or not node.get("children")
        if not is_root and not atomic:
            stats = _topic_stats(node, atoms_by_temp)
            section_id = node["temp_id"]
            sections.append({
                "section_id": section_id,
                "graph_version": version,
                "title": node["title"],
                "root": root_title,
                "depth": node.get("depth"),
                "order": order,
                "summary": node.get("summary", ""),
                "parent_section": parent_section,
                **stats,
            })
            if parent_section is not None:
                section_links.append({"parent_id": parent_section, "child_id": section_id})
            for child_order, child in enumerate(node.get("children", [])):
                walk(child, root_title, section_id, child_order)
            return

        if not is_root and atomic:
            temp_id = node["temp_id"]
            if temp_id not in atoms_by_temp:
                return  # atom removed during review: keep the tree, drop the link
            node_id = id_map.get(temp_id, temp_id)
            part_of_topics.append({"node_id": node_id, "topic_title": root_title})
            if parent_section is not None:
                part_of_sections.append({"node_id": node_id, "section_id": parent_section})
            return

        # root node: a Topic
        stats = _topic_stats(node, atoms_by_temp)
        topics.append({
            "graph_version": version,
            "title": node["title"],
            "order": order,
            "summary": node.get("summary", ""),
            **stats,
        })
        for child_order, child in enumerate(node.get("children", [])):
            walk(child, root_title, None, child_order)

    for root_order, root in enumerate(tree):
        walk(root, root["title"], None, root_order)
    return {
        "topics": topics,
        "sections": sections,
        "section_links": section_links,
        "part_of_topics": part_of_topics,
        "part_of_sections": part_of_sections,
    }


# ----------------------------- entry point -----------------------------

def build_knowledge_graph(atoms: list[dict], edges: list[dict], tree: list[dict] | None,
                          version: int, course: str = "", kind: str = "",
                          id_map: dict[str, str] | None = None) -> dict:
    """Assemble the full typed graph payload for one graph version.

    ``id_map`` maps ``temp_id -> node_id`` (from ``freeze.build_node_rows``); it
    is recomputed from the atoms when omitted.
    """
    if id_map is None:
        from bachelor_s_project_i_lms.graph.freeze import node_id_for
        id_map = {a["temp_id"]: node_id_for(a) for a in atoms}

    atoms_by_temp = {a["temp_id"]: a for a in atoms}
    prereq_pairs = _prereq_pairs(edges)
    related = related_edges(atoms, edges, id_map)
    contrasts = contrast_edges(atoms, edges, id_map)
    related = [e for e in related if e["from_id"] != e["to_id"]]
    contrasts = [e for e in contrasts if e["from_id"] != e["to_id"]]

    related_pairs = {_ordered(e["from_id"], e["to_id"]) for e in related}
    # RELATIONSHIP key is node ids; keep contrast/related disjoint so the same
    # pair does not carry two contradictory "related" claims.
    contrasts = [c for c in contrasts
                 if (c["from_id"], c["to_id"]) not in related_pairs]

    analytics = _prereq_analytics(atoms, edges)
    related_degree: dict[str, int] = defaultdict(int)
    for e in related:
        related_degree[e["from_id"]] += 1
        related_degree[e["to_id"]] += 1

    atom_rows = []
    misconceptions: dict[str, dict] = {}
    chunks: dict[str, dict] = {}
    grounded_in: list[dict] = []
    has_misconception: list[dict] = []
    for atom in atoms:
        temp_id = atom["temp_id"]
        node_id = id_map[temp_id]
        stats = analytics[temp_id]
        atom_rows.append({
            "node_id": node_id,
            "graph_version": version,
            "in_degree": stats["in_degree"],
            "out_degree": stats["out_degree"],
            "learning_stage": stats["learning_stage"],
            "is_foundational": stats["is_foundational"],
            "is_terminal": stats["is_terminal"],
            "related_degree": related_degree.get(node_id, 0),
            "chunk_count": len(_chunks(atom)),
        })
        for chunk_id in _chunks(atom):
            chunks.setdefault(chunk_id, {"graph_version": version,
                                         "chunk_id": chunk_id,
                                         "page": _parse_page(chunk_id)})
            grounded_in.append({"node_id": node_id, "chunk_id": chunk_id})
        for item in _misconceptions(atom):
            key = item["id"]
            misconceptions.setdefault(key, {
                "graph_version": version,
                "misconception_id": key,
                "description": item["description"],
            })
            has_misconception.append({"node_id": node_id,
                                      "misconception_id": key})

    hierarchy = _hierarchy(tree or [], atoms_by_temp, version, id_map)
    course_id = slug(course) if course else f"course-v{version}"
    course_node = {
        "course_id": course_id,
        "name": course or course_id,
        "kind": kind,
        "graph_version": version,
        "schema_version": SCHEMA_VERSION,
    }

    stats = {
        "n_atoms": len(atom_rows),
        "n_topics": len(hierarchy["topics"]),
        "n_sections": len(hierarchy["sections"]),
        "n_prerequisite_edges": len(edges),
        "n_related_edges": len(related),
        "n_contrast_edges": len(contrasts),
        "n_misconceptions": len(misconceptions),
        "n_source_chunks": len(chunks),
        "n_foundational": sum(1 for s in analytics.values() if s["is_foundational"]),
        "n_terminal": sum(1 for s in analytics.values() if s["is_terminal"]),
        "max_learning_stage": max((s["learning_stage"] for s in analytics.values()),
                                  default=0),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "course": course_node,
        "topics": hierarchy["topics"],
        "sections": hierarchy["sections"],
        "section_links": hierarchy["section_links"],
        "part_of_topics": hierarchy["part_of_topics"],
        "part_of_sections": hierarchy["part_of_sections"],
        "atom_analytics": atom_rows,
        "related": related,
        "contrasts": contrasts,
        "misconceptions": sorted(misconceptions.values(), key=lambda m: m["misconception_id"]),
        "chunks": sorted(chunks.values(), key=lambda c: c["chunk_id"]),
        "grounded_in": sorted(grounded_in, key=lambda g: (g["node_id"], g["chunk_id"])),
        "has_misconception": sorted(has_misconception,
                                    key=lambda h: (h["node_id"], h["misconception_id"])),
        "stats": stats,
    }
