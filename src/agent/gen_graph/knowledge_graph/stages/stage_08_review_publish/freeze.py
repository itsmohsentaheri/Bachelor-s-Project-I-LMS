"""Phase 8: freeze the reviewed graph and publish it as ``graph_v1``.

The reviewed checkpoints are the single source of truth for what gets published:

1. Verify they are a faithful delta of the Phase 6 output — ``reviewed_atoms`` /
   ``reviewed_edges`` must equal ``apply_edits(atoms, final_edges, review_edits)``.
   This catches a stale review file (e.g. ``validate`` re-run after review).
2. Run the Phase 1 gate on the graph being frozen: required metadata, valid
   types/ranges, known edge endpoints, no self-loops/duplicates/cycles, every
   chapter owns at least one atom, and every ``source_ref`` chunk exists in the
   database.
3. Give every atom a permanent ``node_id`` = hash(normalized learning_objective +
   sorted source_ref). Temp ids are tree artifacts; this id survives rebuilds.
4. Insert the graph into Neo4j — ``(:GraphVersion)`` (draft), ``(:Topic)``,
   ``(:Atom)`` and ``[:PREREQUISITE_OF]`` edges — in ONE transaction, then set the
   version to ``frozen``. Any failure rolls everything back, so a half-published
   version can never exist. (The graph used to live in the PostgreSQL
   ``graph_versions`` / ``nodes`` / ``edges`` tables; it is a graph, so it now
   lives in a graph database.)

The checkpoints on disk are never modified: they remain the audit trail.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

from sqlalchemy import text

from knowledge_graph.stages.stage_08_review_publish import neo4j_store, review
from knowledge_graph.stages.stage_05_metadata.atom_meta import ATOMS_PATH, load_atoms
from knowledge_graph.stages.stage_03_decomposition.decompose import CHECKPOINT_PATH
from knowledge_graph.stages.stage_07_validation.validate import FINAL_EDGES_PATH, _sccs
from knowledge_graph.sources.atom_sources import validate_source_passages

from knowledge_graph.paths import CHECKPOINTS
REVIEWED_ATOMS_PATH = CHECKPOINTS / "reviewed_atoms.json"
REVIEWED_EDGES_PATH = CHECKPOINTS / "reviewed_edges.json"
REPORT_PATH = CHECKPOINTS / "freeze_report.json"

GRAPH_VERSION = 1
NODE_TYPES = {"concept", "practical", "test", "reading"}
EDGE_ORIGINS = {"local", "cross_branch", "manual"}
NODE_ID_HEX = 24  # 96 bits: collision-safe for any realistic graph size


# ----------------------------- identity -----------------------------

def normalize_text(value: str) -> str:
    """NFKD, lowercase, whitespace-collapsed — the same atom must hash the same."""
    s = unicodedata.normalize("NFKD", value or "").lower().strip()
    return " ".join(s.split())


def node_id_for(atom: dict) -> str:
    """Stable id from normalized learning objective + sorted source chunks.

    When an atom carries embedded source snapshots, their content hashes also
    participate in identity: identical chunks produce the same id, while a
    changed passage (e.g. a re-extraction) produces a new id rather than silently
    reusing stale source text.
    """
    refs = ",".join(sorted(str(c) for c in atom.get("source_chunk_ids") or []))
    snapshot_hashes = sorted(
        str(passage.get("content_hash") or "")
        for passage in (atom.get("source_passages") or [])
        if isinstance(passage, dict)
    )
    objective = normalize_text(atom.get("learning_objective", ""))
    payload = f"{objective}\x1f{refs}"
    if snapshot_hashes:
        payload += "\x1f" + ",".join(snapshot_hashes)
    if not objective and not refs:
        # Unannotated atom (flagged needs_review, no metadata yet): fall back to
        # title + temp_id so every atom still gets a distinct id. The freeze gate
        # rejects these anyway; this keeps the unattended web publish working.
        payload = f"\x1f{normalize_text(atom.get('title', ''))}\x1f{atom.get('temp_id', '')}"
    return "n_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:NODE_ID_HEX]


def dedupe_atoms(atoms: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Drop atoms that share a node_id (identical objective + provenance).

    Same keep-the-first rule the review phase applies when merging duplicates —
    this is the pipeline's unattended equivalent. Returns the unique atoms plus
    a temp_id -> node_id map covering EVERY atom, so edges that pointed at a
    dropped duplicate are rewired to the kept node.
    """
    id_map: dict[str, str] = {}
    unique: list[dict] = []
    seen: set[str] = set()
    for a in atoms:
        tid = a["temp_id"]
        if tid in id_map:
            continue  # the same tree artifact listed twice: keep the first
        node_id = node_id_for(a)
        id_map[tid] = node_id
        if node_id not in seen:
            seen.add(node_id)
            unique.append(a)
    return unique, id_map


def dedupe_edges(edge_rows: list[dict]) -> list[dict]:
    """Keep one edge per (from_id, to_id) pair: the most confident, manual first.

    Merging duplicate atoms can alias two temp-level edges onto the same node
    pair. Storage keys edges by that pair (like the old SQL primary key), so
    keep the best candidate — the same confidence/origin ranking the review
    phase applies when merging duplicate nodes.
    """
    origin_rank = {"manual": 3, "cross_branch": 2, "local": 1}
    best: dict[tuple[str, str], dict] = {}
    for e in edge_rows:
        pair = (e["from_id"], e["to_id"])
        current = best.get(pair)
        if current is None or (e["confidence"], origin_rank.get(e.get("origin"), 0)) > (
                current["confidence"], origin_rank.get(current.get("origin"), 0)):
            best[pair] = e
    return list(best.values())


# ----------------------------- row building -----------------------------

def build_node_rows(atoms: list[dict], version: int = GRAPH_VERSION) -> tuple[list[dict], dict[str, str]]:
    """Graph rows for the atoms plus the temp_id -> node_id map used by edges.

    Metadata fields use ``.get`` (not ``[]``): a ``needs_review`` atom can lack
    every metadata key (atom_meta skips ungrounded atoms), and the unattended
    web publish still stores them — missing values become absent properties.
    The Phase 8 gate keeps rejecting such atoms before any CLI publish.

    ``toc_order`` records the atom's position in the document (atoms.json is in
    table-of-contents order). Neo4j has no inherent order, so this property is
    what lets the linear reading path be rebuilt after publication.
    """
    rows: list[dict] = []
    id_map: dict[str, str] = {}
    for toc_order, a in enumerate(atoms):
        node_id = node_id_for(a)
        id_map[a["temp_id"]] = node_id
        passages = a.get("source_passages") or []
        source_ref = list(a.get("source_chunk_ids") or [])
        if passages and not source_ref:
            source_ref = [passage.get("chunk_id") for passage in passages if passage.get("chunk_id")]
        snapshot_version = a.get("source_snapshot_version")
        if snapshot_version is None and passages:
            snapshot_version = passages[0].get("snapshot_version")
        rows.append({
            "node_id": node_id,
            "graph_version": version,
            "toc_order": toc_order,
            "title": a["title"],
            "learning_objective": a.get("learning_objective"),
            "type": a.get("type"),
            "difficulty_weight": a.get("difficulty_weight"),
            "estimated_time_min": a.get("estimated_time_min"),
            "source_ref": source_ref,
            "source_passages": json.dumps(passages, ensure_ascii=False),
            "related_resources": json.dumps(a.get("related_resources") or [], ensure_ascii=False),
            "source_coverage": a.get("source_coverage"),
            "source_relevance": json.dumps(a.get("source_relevance") or {}, ensure_ascii=False),
            "rejected_source_chunk_ids": list(a.get("rejected_source_chunk_ids") or []),
            "source_snapshot_version": snapshot_version,
            "misconceptions": json.dumps(a.get("common_misconceptions") or [], ensure_ascii=False),
            "needs_review": bool(a.get("needs_review")),
            "parent_topic": a.get("root"),
        })
    return rows, id_map


def build_edge_rows(edges: list[dict], id_map: dict[str, str],
                    version: int = GRAPH_VERSION) -> list[dict]:
    return [{
        "graph_version": version,
        "from_id": id_map[e["from_temp_id"]],
        "to_id": id_map[e["to_temp_id"]],
        "confidence": float(e["confidence"]),
        "rationale": e.get("rationale", ""),
        "origin": e.get("origin", "local"),
    } for e in edges]


# ----------------------------- gate -----------------------------

def check_gate(atoms: list[dict], edges: list[dict],
               chunk_ids: Optional[set[str]] = None,
               tree_roots: Optional[list[str]] = None) -> dict:
    """Phase 1 gate on the graph about to be frozen. Returns {errors, warnings, stats}."""
    errors: list[str] = []
    warnings: list[str] = []
    by_id = {a["temp_id"]: a for a in atoms}

    for a in atoms:
        tid = a.get("temp_id", "<missing>")
        for field in ("title", "learning_objective", "type", "difficulty_weight",
                      "estimated_time_min", "root"):
            if a.get(field) in (None, ""):
                errors.append(f"{tid}: missing {field}")
        if a.get("type") not in NODE_TYPES:
            errors.append(f"{tid}: invalid type {a.get('type')!r}")
        difficulty = a.get("difficulty_weight")
        if not isinstance(difficulty, int) or not 1 <= difficulty <= 5:
            errors.append(f"{tid}: difficulty_weight must be 1..5, got {difficulty!r}")
        minutes = a.get("estimated_time_min")
        if not isinstance(minutes, int) or minutes <= 0:
            errors.append(f"{tid}: estimated_time_min must be > 0, got {minutes!r}")
        passages = a.get("source_passages") or []
        coverage = a.get("source_coverage")
        if passages:
            report = validate_source_passages(passages)
            for err in report["errors"]:
                errors.append(f"{tid}: {err}")
            passage_ids = [passage.get("chunk_id") for passage in passages]
            if list(a.get("source_chunk_ids") or []) != passage_ids:
                errors.append(f"{tid}: source_chunk_ids do not match source_passages")
            if not any(passage.get("provenance") == "document" for passage in passages):
                errors.append(f"{tid}: source_passages contain no document evidence")
            degraded = [
                passage.get("chunk_id")
                for passage in passages
                if (passage.get("extraction_metadata") or {}).get("quality_status") in ("degraded", "failed")
            ]
            if degraded:
                warnings.append(f"{tid}: degraded extraction quality in {len(degraded)} passage(s)")
        elif not a.get("source_chunk_ids"):
            if coverage == "insufficient" and a.get("needs_review"):
                warnings.append(f"{tid}: retained with insufficient source coverage")
            else:
                errors.append(f"{tid}: no source_ref (provenance required)")
        elif chunk_ids is not None:
            missing = sorted(set(a["source_chunk_ids"]) - chunk_ids)
            if missing:
                errors.append(f"{tid}: source_ref not in book_chunks: {missing}")

    node_ids = [node_id_for(a) for a in atoms]
    for node_id, count in Counter(node_ids).items():
        if count > 1:
            errors.append(f"duplicate node_id {node_id} ({count} atoms)")
    for temp_id, count in Counter(a.get("temp_id") for a in atoms).items():
        if count > 1:
            errors.append(f"duplicate temp_id {temp_id} ({count} atoms)")

    seen_pairs: set[tuple[str, str]] = set()
    for e in edges:
        u, v = e.get("from_temp_id"), e.get("to_temp_id")
        if u not in by_id or v not in by_id:
            errors.append(f"edge {u}->{v}: unknown endpoint")
            continue
        if u == v:
            errors.append(f"edge {u}->{v}: self-loop")
        if (u, v) in seen_pairs:
            errors.append(f"edge {u}->{v}: duplicate")
        seen_pairs.add((u, v))
        if e.get("origin") not in EDGE_ORIGINS:
            errors.append(f"edge {u}->{v}: invalid origin {e.get('origin')!r}")
        confidence = e.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            errors.append(f"edge {u}->{v}: confidence must be 0..1, got {confidence!r}")

    nodes = list(by_id)
    self_ids = {e["from_temp_id"] for e in edges if e["from_temp_id"] == e["to_temp_id"]}
    for comp in _sccs(nodes, edges):
        if len(comp) > 1 or comp[0] in self_ids:
            errors.append("cycle: " + " -> ".join(by_id[n]["title"] for n in comp))

    roots = Counter(a.get("root") for a in atoms)
    for root, count in roots.items():
        if not root:
            errors.append("atom with empty root")
    if tree_roots is not None:
        missing_roots = sorted(set(tree_roots) - set(roots))
        if missing_roots:
            errors.append(f"syllabus headings without atoms: {missing_roots}")
    flagged = [a["temp_id"] for a in atoms if a.get("needs_review")]
    if flagged:
        warnings.append(f"{len(flagged)} atoms still needs_review: {flagged}")

    return {
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "n_atoms": len(atoms),
            "n_edges": len(edges),
            "n_roots": len(roots),
            "n_flagged": len(flagged),
            "edge_origins": dict(Counter(e.get("origin") for e in edges)),
        },
    }


# ----------------------------- staleness -----------------------------

def check_staleness(reviewed_atoms: list[dict], reviewed_edges: list[dict],
                    atoms: list[dict], final_edges: list[dict], edits: dict) -> list[str]:
    """Reviewed files must equal re-applying the edits to the Phase 6 output."""
    expected_atoms, expected_edges, _ = review.apply_edits(atoms, final_edges, edits)
    errors: list[str] = []

    if {a["temp_id"] for a in reviewed_atoms} != {a["temp_id"] for a in expected_atoms}:
        errors.append("reviewed_atoms: temp_id set differs from atoms.json")
    else:
        by_id = {a["temp_id"]: a for a in expected_atoms}
        for a in reviewed_atoms:
            if a != by_id[a["temp_id"]]:
                errors.append(f"reviewed_atoms[{a['temp_id']}]: differs from atoms + review_edits")

    def pairs(items: list[dict]) -> set[tuple[str, str]]:
        return {(e["from_temp_id"], e["to_temp_id"]) for e in items}

    if pairs(reviewed_edges) != pairs(expected_edges):
        errors.append("reviewed_edges: edge set differs from final_edges + review_edits")
    else:
        by_pair = {(e["from_temp_id"], e["to_temp_id"]): e for e in expected_edges}
        for e in reviewed_edges:
            if e != by_pair[(e["from_temp_id"], e["to_temp_id"])]:
                errors.append(f"reviewed_edges[{(e['from_temp_id'], e['to_temp_id'])}]: differs")

    return errors


# ----------------------------- publish -----------------------------

def publish(session, atoms: list[dict], edges: list[dict], version: int = GRAPH_VERSION,
             course: str = "", kind: str = "", notes: str = "") -> dict:
    """Insert and freeze one version in Neo4j.

    ``session`` is a Neo4j driver session; the whole publish runs in one
    transaction (see ``neo4j_store.store_graph``), so a half-published version
    can never exist.
    """
    node_rows, id_map = build_node_rows(atoms, version)
    edge_rows = build_edge_rows(edges, id_map, version)
    out = neo4j_store.store_graph(session, node_rows, edge_rows, version,
                                  course=course, kind=kind, notes=notes)
    out["id_map"] = id_map
    return out


def _input_hashes(paths: list[Path]) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in paths if p.exists()
    }


def _load_chunk_ids(conn=None) -> set[str]:
    """Every chunk_id present in the CSV chunk store — the provenance source of truth."""
    if conn is not None:
        return {row[0] for row in conn.execute(text("SELECT chunk_id FROM book_chunks")).all()}
    from knowledge_graph.sources import chunk_store

    return chunk_store.all_chunk_ids()


# ----------------------------- entry point -----------------------------

def run(
    version: int = GRAPH_VERSION,
    dry_run: bool = False,
    session=None,
    reviewed_atoms_path: Path = REVIEWED_ATOMS_PATH,
    reviewed_edges_path: Path = REVIEWED_EDGES_PATH,
    atoms_path: Optional[Path] = None,
    final_edges_path: Optional[Path] = None,
    tree_path: Optional[Path] = CHECKPOINT_PATH,
    edits_path: Path = review.EDITS_PATH,
    report_path: Path = REPORT_PATH,
    chunk_ids: Optional[set[str]] = None,
    check_db: bool = True,
) -> dict:
    """Verify, gate and publish ``graph_v1`` (or dry-run the checks)."""
    if not reviewed_atoms_path.exists() or not reviewed_edges_path.exists():
        raise RuntimeError("missing reviewed_atoms/reviewed_edges — run Phase 7 first")
    reviewed_atoms = json.loads(reviewed_atoms_path.read_text(encoding="utf-8"))
    reviewed_edges = json.loads(reviewed_edges_path.read_text(encoding="utf-8"))

    atoms = load_atoms(atoms_path) if atoms_path is not None else load_atoms()
    edges_file = final_edges_path or FINAL_EDGES_PATH
    if atoms is None or not edges_file.exists():
        raise RuntimeError("missing atoms.json/final_edges.json — cannot verify staleness")
    final_edges = json.loads(edges_file.read_text(encoding="utf-8"))
    edits = json.loads(edits_path.read_text(encoding="utf-8")) if edits_path.exists() else {}

    tree = json.loads(tree_path.read_text(encoding="utf-8")) if tree_path and tree_path.exists() else None
    tree_roots = [r["title"] for r in tree] if tree is not None else None

    warnings: list[str] = []
    if chunk_ids is None and check_db:
        try:
            chunk_ids = _load_chunk_ids()
        except Exception as exc:  # DB unavailable: keep the gate useful offline
            warnings.append(f"provenance check skipped (book_chunks unavailable: {exc})")

    errors = check_staleness(reviewed_atoms, reviewed_edges, atoms, final_edges, edits)
    gate = check_gate(reviewed_atoms, reviewed_edges, chunk_ids=chunk_ids, tree_roots=tree_roots)
    errors.extend(gate["errors"])
    warnings.extend(gate["warnings"])

    report = {
        "version": version,
        "dry_run": dry_run,
        "errors": errors,
        "warnings": warnings,
        "stats": gate["stats"],
        "inputs": _input_hashes([atoms_path or ATOMS_PATH, edges_file, edits_path,
                                 reviewed_atoms_path, reviewed_edges_path]),
    }

    if errors:
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        for err in errors:
            print(f"! {err}")
        raise RuntimeError("freeze gate failed — nothing was published")

    if dry_run:
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"= dry run OK: {gate['stats']['n_atoms']} atoms, {gate['stats']['n_edges']} edges")
        for warning in warnings:
            print(f"! {warning}")
        return report

    notes = json.dumps({"source": "phase8", "inputs": report["inputs"]}, ensure_ascii=False)
    if session is not None:
        published = publish(session, reviewed_atoms, reviewed_edges, version, notes=notes)
    else:
        with neo4j_store.open_session() as neo_session:
            published = publish(neo_session, reviewed_atoms, reviewed_edges, version, notes=notes)

    report["published"] = {"n_nodes": published["n_nodes"], "n_edges": published["n_edges"]}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"= published graph_version {version} in Neo4j: {published['n_nodes']} nodes, "
          f"{published['n_edges']} edges, status=frozen")
    for warning in warnings:
        print(f"! {warning}")
    return report


if __name__ == "__main__":
    run()
