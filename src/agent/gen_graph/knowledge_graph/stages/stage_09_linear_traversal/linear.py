"""Linear (table-of-contents) traversal of a generated course graph.

The prerequisite graph is great for answering "what do I need first?", but a
learner who simply wants to read the book front to back needs a different
order: the order the material appears in the source. That order is already
preserved by the pipeline:

    course.md roots           (chapter order)
      -> tree.json            (pre-order topic tree, document order)
        -> atoms.json         (atomic leaves, document order)

This module turns those checkpoints into an explicit reading path. Every step
is numbered, carries its chapter/root and depth, and (for atoms) the stable
``node_id`` used by Neo4j, so the same path can be rendered, exported to CSV,
or joined against learner state.

Nothing here calls an LLM or a database: building the path is pure, cheap and
deterministic. ``run_from_neo4j`` is the only database-aware entry point, and
it reads the ``toc_order`` property written at publish time.
"""
from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional


CSV_FIELDS = (
    "position",
    "kind",
    "depth",
    "root",
    "title",
    "parent_title",
    "temp_id",
    "node_id",
    "learning_objective",
    "estimated_time_min",
    "needs_review",
    "source_chunk_ids",
)


@dataclass(frozen=True)
class ReadingStep:
    """One position in the linear reading path."""

    position: int
    kind: str  # "topic" (a chapter/subtopic heading) or "atom" (a learning unit)
    depth: int
    root: str
    title: str
    temp_id: str
    parent_title: Optional[str] = None
    node_id: Optional[str] = None
    learning_objective: Optional[str] = None
    estimated_time_min: Optional[int] = None
    needs_review: bool = False
    source_chunk_ids: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["source_chunk_ids"] = list(self.source_chunk_ids)
        return data


def _node_id_for(atom: dict) -> Optional[str]:
    """Stable Neo4j id for an atom, without importing the heavy stage at module load."""
    from knowledge_graph.stages.stage_08_review_publish.freeze import node_id_for

    return node_id_for(atom)


def _merged(node: dict, atoms_by_temp_id: dict[str, dict]) -> dict:
    """Tree nodes may predate metadata; fill gaps from the flat atoms list."""
    atom = atoms_by_temp_id.get(node.get("temp_id", ""))
    if not atom:
        return node
    merged = dict(node)
    for key, value in atom.items():
        if merged.get(key) in (None, "", [], ()) and value not in (None, "", [], ()):
            merged[key] = value
    return merged


def _step(position: int, node: dict, parent_title: Optional[str]) -> ReadingStep:
    is_atom = bool(node.get("is_atomic"))
    # Atoms read back from Neo4j already carry their stable id; tree atoms have
    # to derive it from objective + provenance.
    node_id = node.get("node_id") or (_node_id_for(node) if is_atom else None)
    return ReadingStep(
        position=position,
        kind="atom" if is_atom else "topic",
        depth=int(node.get("depth") or 0),
        root=node.get("root") or "",
        title=node.get("title") or "",
        temp_id=node.get("temp_id") or "",
        parent_title=parent_title,
        node_id=node_id,
        learning_objective=node.get("learning_objective"),
        estimated_time_min=node.get("estimated_time_min"),
        needs_review=bool(node.get("needs_review")),
        source_chunk_ids=tuple(node.get("source_chunk_ids") or ()),
    )


def _walk(nodes: Iterable[dict], parent_title: Optional[str],
          atoms_by_temp_id: dict[str, dict], counter: list[int]) -> Iterable[ReadingStep]:
    """Depth-first pre-order: heading first, then its children in source order."""
    for raw in nodes:
        node = _merged(raw, atoms_by_temp_id)
        counter[0] += 1
        yield _step(counter[0], node, parent_title)
        children = node.get("children") or []
        if children:
            yield from _walk(children, node.get("title"), atoms_by_temp_id, counter)


def steps_from_tree(tree: list[dict], atoms: Optional[list[dict]] = None) -> list[ReadingStep]:
    """Linear path over the topic tree, in table-of-contents order."""
    atoms_by_temp_id = {a.get("temp_id"): a for a in (atoms or []) if a.get("temp_id")}
    return list(_walk(tree, None, atoms_by_temp_id, [0]))


def steps_from_atoms(atoms: list[dict]) -> list[ReadingStep]:
    """Fallback: atoms.json is already stored in document order."""
    return [
        _step(position, atom, None)
        for position, atom in enumerate(atoms, start=1)
    ]


def build_reading_path(tree: Optional[list[dict]] = None,
                       atoms: Optional[list[dict]] = None) -> list[ReadingStep]:
    """Build the linear path, preferring the full tree when it is available."""
    if tree is None and atoms is None:
        raise ValueError("provide tree and/or atoms to build a reading path")
    if tree is not None:
        return steps_from_tree(tree, atoms)
    return steps_from_atoms(atoms or [])


def load_tree(path: Path) -> Optional[list[dict]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def load_atoms(path: Path) -> Optional[list[dict]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_json(steps: list[ReadingStep], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([step.to_dict() for step in steps], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def write_csv(steps: list[ReadingStep], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for step in steps:
            row = step.to_dict()
            row["source_chunk_ids"] = " | ".join(step.source_chunk_ids)
            writer.writerow({key: row.get(key, "") if row.get(key) is not None else ""
                             for key in CSV_FIELDS})
    return path


def run(tree_path: Optional[Path] = None, atoms_path: Optional[Path] = None,
        json_path: Optional[Path] = None, csv_path: Optional[Path] = None) -> list[ReadingStep]:
    """Load checkpoints, build the path, and optionally write JSON/CSV artifacts."""
    tree = load_tree(tree_path) if tree_path else None
    atoms = load_atoms(atoms_path) if atoms_path else None
    steps = build_reading_path(tree=tree, atoms=atoms)
    if json_path:
        write_json(steps, json_path)
    if csv_path:
        write_csv(steps, csv_path)
    return steps


def run_from_neo4j(session, version: Optional[int] = None,
                   json_path: Optional[Path] = None,
                   csv_path: Optional[Path] = None) -> list[ReadingStep]:
    """Read a published graph's ``toc_order`` and rebuild its linear path."""
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    if version is None:
        version = neo4j_store.latest_version(session)
        if version is None:
            raise ValueError("no published graph version found in Neo4j")
    atoms = neo4j_store.linear_atoms(session, version)
    steps = steps_from_atoms(atoms)
    if json_path:
        write_json(steps, json_path)
    if csv_path:
        write_csv(steps, csv_path)
    return steps


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the table-of-contents (linear) reading path for a course graph."
    )
    parser.add_argument("--tree", type=Path, help="checkpoints/tree.json")
    parser.add_argument("--atoms", type=Path, help="checkpoints/atoms.json")
    parser.add_argument("--json", type=Path, dest="json_path", help="write the path as JSON")
    parser.add_argument("--csv", type=Path, dest="csv_path", help="write the path as CSV")
    parser.add_argument("--neo4j-version", type=int,
                        help="read a published graph version from Neo4j instead of files")
    args = parser.parse_args()

    if args.neo4j_version is not None:
        from knowledge_graph.stages.stage_08_review_publish import neo4j_store

        with neo4j_store.open_session() as session:
            steps = run_from_neo4j(session, args.neo4j_version,
                                   json_path=args.json_path, csv_path=args.csv_path)
    else:
        if not args.tree and not args.atoms:
            parser.error("pass --tree/--atoms, or --neo4j-version")
        steps = run(tree_path=args.tree, atoms_path=args.atoms,
                    json_path=args.json_path, csv_path=args.csv_path)
    print(f"= linear reading path: {len(steps)} steps")


if __name__ == "__main__":
    main()
