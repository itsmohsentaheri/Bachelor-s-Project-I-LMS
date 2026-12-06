"""Import CSV, JSON, or GraphML knowledge graphs into Neo4j."""
from __future__ import annotations

import csv
import base64
import hashlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

# Node sends UTF-8 JSON over pipes. Windows' active console code page may not
# represent punctuation present in imported node labels, so use UTF-8 for both
# directions and keep diagnostics from failing on an unexpected surrogate.
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")

project = Path(__import__("os").environ["BACHELOR_PROJECT_DIR"])
sys.path.insert(0, str(project / "src" / "agent" / "gen_graph"))


def _key(row: dict, *keys: str, default: str = "") -> str:
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    for name in keys:
        value = lowered.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return default


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clean(value: Any) -> Any:
    """Replace lone UTF-16 surrogates so strings remain valid UTF-8 for storage."""
    if isinstance(value, str):
        return "".join("\uFFFD" if 0xD800 <= ord(char) <= 0xDFFF else char for char in value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {_clean(key): _clean(item) for key, item in value.items()}
    return value


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _graphml(raw: str) -> tuple[list[dict], list[dict]]:
    root = ET.fromstring(raw)
    ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
    keys = {item.get("id"): item.get("attr.name", item.get("id")) for item in root.findall("g:key", ns)}
    graph = root.find("g:graph", ns)
    if graph is None:
        raise ValueError("GraphML is missing its graph element.")
    nodes = []
    for node in graph.findall("g:node", ns):
        props = {keys.get(data.get("key"), data.get("key")): data.text or "" for data in node.findall("g:data", ns)}
        props.setdefault("id", node.get("id", ""))
        props.setdefault("title", props.get("label") or props["id"])
        nodes.append(props)
    edges = []
    for edge in graph.findall("g:edge", ns):
        edges.append({"from": edge.get("source"), "to": edge.get("target"), "rationale": "Imported graph edge"})
    return nodes, edges


def _parse(raw: str, filename: str) -> tuple[list[dict], list[dict]]:
    ext = Path(filename).suffix.lower()
    if ext in (".json", ".jsonld"):
        payload = json.loads(raw)
        if isinstance(payload, list):
            nodes, edges = payload, []
        elif isinstance(payload, dict):
            nodes = payload.get("nodes") or payload.get("vertices") or []
            edges = payload.get("edges") or payload.get("links") or []
        else:
            raise ValueError("JSON graph must contain nodes and edges arrays.")
        return nodes, edges
    if ext in (".graphml", ".xml"):
        return _graphml(raw)
    if ext != ".csv":
        raise ValueError("Upload a .csv, .json, .jsonld, .graphml, or .xml file.")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows:
        raise ValueError("The CSV is empty or has no header row.")
    first = rows[0]
    headers = {str(k).strip().lower() for k in first}
    if headers.intersection({"from", "source", "from_id", "source_id"}) and headers.intersection({"to", "target", "to_id", "target_id"}):
        return [], rows
    if not headers.intersection({"title", "name", "label"}):
        raise ValueError("CSV needs node columns (title/name) or edge columns (from/to).")
    return rows, []


def normalize(nodes: list[dict], edges: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ValueError("Graph nodes and edges must be arrays.")
    atoms: list[dict] = []
    refs: dict[str, str] = {}
    titles: dict[str, str] = {}
    for index, item in enumerate(nodes):
        if not isinstance(item, dict):
            continue
        title = _key(item, "title", "name", "label")
        if not title:
            continue
        raw_id = _key(item, "temp_id", "id", "node_id", default=f"node-{index + 1}")
        temp_id = re.sub(r"[^A-Za-z0-9_-]", "_", raw_id)[:80] or f"node-{index + 1}"
        if temp_id in refs:
            raise ValueError(f"Duplicate node id: {raw_id}")
        root = _key(item, "root", "topic", "chapter", "category", "group", default="Imported graph")
        objective = _key(item, "learning_objective", "objective", "description", "summary", default=title)
        atoms.append({"temp_id": temp_id, "title": title, "root": root,
                      "learning_objective": objective, "type": _key(item, "type", default="concept").lower(),
                      "difficulty_weight": max(1, min(5, round(_number(_key(item, "difficulty_weight", "difficulty"), 3)))),
                      "estimated_time_min": max(1, round(_number(_key(item, "estimated_time_min", "minutes"), 10))),
                      "needs_review": False, "common_misconceptions": [], "source_chunk_ids": [],
                      "parent_temp_id": "", "depth": 0, "is_atomic": True})
        refs[raw_id] = temp_id
        refs[temp_id] = temp_id
        titles[title.casefold()] = temp_id
    # An edge list may be supplied without a separate node list.
    def resolve(value: Any) -> str:
        name = str(value or "").strip()
        if name in refs:
            return refs[name]
        if name.casefold() in titles:
            return titles[name.casefold()]
        tid = re.sub(r"[^A-Za-z0-9_-]", "_", name)[:80]
        if not tid:
            raise ValueError("An edge is missing a source or target node.")
        if tid not in refs.values():
            atoms.append({"temp_id": tid, "title": name, "root": "Imported graph", "learning_objective": name,
                          "type": "concept", "difficulty_weight": 3, "estimated_time_min": 10,
                          "needs_review": False, "common_misconceptions": [], "source_chunk_ids": [],
                          "parent_temp_id": "", "depth": 0, "is_atomic": True})
        refs[name] = tid
        titles[name.casefold()] = tid
        return tid

    links = []
    pairs = set()
    for item in edges:
        if not isinstance(item, dict):
            continue
        source = _key(item, "from_temp_id", "from", "source", "source_id", "from_id", "prerequisite")
        target = _key(item, "to_temp_id", "to", "target", "target_id", "to_id", "topic")
        if not source or not target:
            continue
        u, v = resolve(source), resolve(target)
        if (u, v) in pairs:
            continue
        pairs.add((u, v))
        links.append({"from_temp_id": u, "to_temp_id": v,
                      "confidence": max(0.0, min(1.0, _number(item.get("confidence"), 1.0))),
                      "rationale": _key(item, "rationale", "description", default="Imported graph edge"),
                      "origin": "manual"})
    # Project graph CSV exports list prerequisite titles on each node row.
    if not edges:
        for item in nodes:
            if not isinstance(item, dict):
                continue
            target_title = _key(item, "title", "name", "label")
            target = titles.get(target_title.casefold())
            prereqs = _key(item, "prerequisites", "prerequisite", "requires")
            for prereq in re.split(r"\s*\|\s*|\s*;\s*", prereqs):
                if prereq.strip() and target:
                    u, v = resolve(prereq.strip()), target
                    if u != v and (u, v) not in pairs:
                        pairs.add((u, v))
                        links.append({"from_temp_id": u, "to_temp_id": v, "confidence": 1.0,
                                      "rationale": "Imported prerequisite", "origin": "manual"})
    if not atoms:
        raise ValueError("No usable graph nodes were found.")
    if len(atoms) > 5000 or len(links) > 20000:
        raise ValueError("Graph is too large (maximum 5,000 nodes and 20,000 edges).")
    from knowledge_graph.stages.stage_07_validation.validate import break_cycles
    links, removed_edges = break_cycles([a["temp_id"] for a in atoms], links)
    return atoms, links, removed_edges


def main() -> None:
    request = _clean(json.load(sys.stdin))
    file_bytes = base64.b64decode(request["content_base64"], validate=True)
    raw = _clean(_decode(file_bytes))
    filename = _clean(request["filename"])
    course = Path(filename).stem[:120] or "Imported graph"
    source_id = hashlib.sha256(file_bytes).hexdigest()
    nodes, edges, removed_edges = normalize(*_parse(raw, filename))
    from knowledge_graph.stages.stage_08_review_publish import freeze, neo4j_store
    chunk_ids = [f"{source_id[:16]}_graph_{i + 1}" for i in range(len(nodes))]
    for atom, chunk_id in zip(nodes, chunk_ids):
        atom["source_chunk_ids"] = [chunk_id]
    with neo4j_store.open_session() as session:
        version = neo4j_store.next_version(session)
        node_rows, id_map = freeze.build_node_rows(nodes, version)
        edge_rows = freeze.build_edge_rows(edges, id_map, version)
        published = neo4j_store.store_graph(session, node_rows, edge_rows, version,
                                            course=course, kind="imported_graph", source_id=source_id)
    import psycopg
    from dotenv import load_dotenv
    import os
    load_dotenv(project / ".env")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO book_chunks (chunk_id, source_id, source_title, page_number, content, token_count, embedding)
                   VALUES (%s, %s, %s, 1, %s, %s, NULL)
                   ON CONFLICT (chunk_id) DO UPDATE SET source_id = EXCLUDED.source_id,
                     source_title = EXCLUDED.source_title, content = EXCLUDED.content,
                     token_count = EXCLUDED.token_count, embedding = NULL""",
                [(chunk_id, source_id, course, f"{atom['title']}. {atom['learning_objective']}",
                  max(1, len((atom['title'] + atom['learning_objective']).split())))
                 for atom, chunk_id in zip(nodes, chunk_ids)],
            )
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=["temp_id", "title", "root", "learning_objective", "type", "difficulty_weight", "estimated_time_min", "prerequisites"])
    writer.writeheader()
    by_id = {atom["temp_id"]: atom for atom in nodes}
    prereqs: dict[str, list[str]] = {atom["temp_id"]: [] for atom in nodes}
    for edge in edges:
        prereqs[edge["to_temp_id"]].append(by_id[edge["from_temp_id"]]["title"])
    for atom in nodes:
        writer.writerow({**{key: atom[key] for key in ("temp_id", "title", "root", "learning_objective", "type", "difficulty_weight", "estimated_time_min")}, "prerequisites": " | ".join(prereqs[atom["temp_id"]])})
    print(json.dumps({"ok": True, "document_id": source_id, "course": course,
                      "nodes": published["n_nodes"], "edges": published["n_edges"],
                      "removed_cycle_edges": len(removed_edges),
                      "csv": output.getvalue()}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:500]}, ensure_ascii=False))
        raise SystemExit(1)
