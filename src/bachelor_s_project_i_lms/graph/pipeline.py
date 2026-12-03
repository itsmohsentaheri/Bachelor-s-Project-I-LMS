"""Control script: run the knowledge-graph pipeline stages in order.

It accepts the addresses (PDF, course file, checkpoint directory) and runs the
same stages the individual modules expose, wiring their inputs/outputs together:

    syllabus_extract -> decompose -> prereqs -> atom_meta -> cross_branch
                     -> validate -> review -> freeze (Neo4j)

Examples
--------
Full run from a PDF::

    python -m bachelor_s_project_i_lms.graph.pipeline \
        --pdf book.pdf --kind textbook --course "AI Engineering" \
        --dataset ai-engineering --course-file courses/ai_engineering.md

Rebuild from an existing course file, reusing the LLM cache::

    python -m bachelor_s_project_i_lms.graph.pipeline \
        --course-file src/bachelor_s_project_i_lms/courses/computer_networks.md \
        --dataset computer-network --kind textbook --course "Computer Networks"

Only some stages::

    python -m bachelor_s_project_i_lms.graph.pipeline --stages validate,review,freeze

The stage modules read a few paths as module globals (``CACHE_DIR``,
``COURSE_FILE``); this script overrides those before each run so an arbitrary
``--workdir`` is honoured without editing any source file.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Optional

STAGES = (
    "syllabus",
    "decompose",
    "prereqs",
    "atom_meta",
    "cross_branch",
    "validate",
    "review",
    "freeze",
)


def _slug(text: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_") or "course"


def _parse_stages(value: Optional[str]) -> tuple[str, ...]:
    if not value or value.strip().lower() == "all":
        return STAGES
    wanted = tuple(s.strip() for s in value.split(",") if s.strip())
    unknown = [s for s in wanted if s not in STAGES]
    if unknown:
        raise SystemExit(
            f"unknown stage(s): {', '.join(unknown)}. Choose from: {', '.join(STAGES)}"
        )
    # Keep canonical order regardless of how the user listed them.
    return tuple(s for s in STAGES if s in wanted)


def _clear_checkpoints(workdir: Path) -> list[str]:
    """Remove checkpoint JSONs but keep the LLM cache (llm_cache/)."""
    removed = []
    for path in sorted(workdir.glob("*.json")):
        path.unlink()
        removed.append(path.name)
    return removed


def _next_version() -> int:
    from bachelor_s_project_i_lms.graph import neo4j_store

    with neo4j_store.open_session() as session:
        return neo4j_store.next_version(session)


def _patch_stage_globals(course_file: Path, cache: Path) -> None:
    """Point the stage modules at this run's course file and cache dirs."""
    from bachelor_s_project_i_lms.graph import (
        atom_meta,
        cross_branch,
        decompose,
        prereqs,
        syllabus_extract,
    )

    decompose.COURSE_FILE = course_file
    decompose.CACHE_DIR = cache / "decompose"
    prereqs.CACHE_DIR = cache / "prereqs"
    atom_meta.CACHE_DIR = cache / "atom_meta"
    cross_branch.CACHE_DIR = cache / "cross_branch"
    syllabus_extract.CACHE_DIR = cache / "syllabus_extract"


def run_pipeline(
    *,
    pdf: Optional[Path] = None,
    course_file: Optional[Path] = None,
    kind: str = "textbook",
    course: str = "",
    dataset: str = "ai-engineering",
    workdir: Optional[Path] = None,
    version: Optional[int] = None,
    stages: Optional[tuple[str, ...]] = None,
    force: bool = False,
    dry_run: bool = False,
    check_db: bool = True,
) -> dict:
    """Run the selected stages in order and return a small summary."""
    from bachelor_s_project_i_lms.graph.paths import checkpoints_for, course_file_for

    stages = STAGES if stages is None else tuple(stages)
    course = course or dataset
    workdir = Path(workdir) if workdir else checkpoints_for(dataset)
    if course_file is None:
        course_file = course_file_for(dataset) if pdf is None else (
            Path(course_file_for(dataset).parent) / f"{_slug(course)}.md"
        )
    course_file = Path(course_file)
    workdir.mkdir(parents=True, exist_ok=True)
    cache = workdir / "llm_cache"

    tree = workdir / "tree.json"
    edges = workdir / "edges.json"
    atoms = workdir / "atoms.json"
    cross = workdir / "cross_edges.json"
    final = workdir / "final_edges.json"
    validation_report = workdir / "validation_report.json"
    review_report = workdir / "review_report.json"
    edits = workdir / "review_edits.json"
    nodes_csv = workdir / "nodes.csv"
    graph_mmd = workdir / "graph.mmd"
    reviewed_atoms = workdir / "reviewed_atoms.json"
    reviewed_edges = workdir / "reviewed_edges.json"
    freeze_report = workdir / "freeze_report.json"

    print(f"= dataset:     {dataset}")
    print(f"= course file: {course_file}")
    print(f"= workdir:     {workdir}")
    print(f"= stages:      {', '.join(stages)}")
    if force:
        removed = _clear_checkpoints(workdir)
        print(f"= force:       removed {len(removed)} checkpoint file(s), kept {cache.name}/")

    if "syllabus" in stages:
        if pdf is None:
            raise SystemExit("--pdf is required to run the syllabus stage")
        from bachelor_s_project_i_lms.graph import syllabus_extract

        _patch_stage_globals(course_file, cache)
        _run_stage("syllabus", lambda: syllabus_extract.extract_syllabus(
            pdf, kind, course, out_path=course_file))

    _patch_stage_globals(course_file, cache)

    if "decompose" in stages:
        from bachelor_s_project_i_lms.graph import decompose

        _run_stage("decompose", lambda: decompose.run(tree_path=tree))

    if "prereqs" in stages:
        from bachelor_s_project_i_lms.graph import prereqs

        _run_stage("prereqs", lambda: prereqs.run(tree_path=tree, edges_path=edges))

    if "atom_meta" in stages:
        from bachelor_s_project_i_lms.graph import atom_meta

        _run_stage("atom_meta", lambda: atom_meta.run(tree_path=tree, atoms_path=atoms))

    if "cross_branch" in stages:
        from bachelor_s_project_i_lms.graph import cross_branch

        _run_stage("cross_branch", lambda: cross_branch.run(
            atoms_path=atoms, edges_path=cross))

    if "validate" in stages:
        from bachelor_s_project_i_lms.graph import validate

        _run_stage("validate", lambda: validate.run(
            tree_path=tree, atoms_path=atoms, local_path=edges, cross_path=cross,
            final_path=final, report_path=validation_report))

    if "review" in stages:
        from bachelor_s_project_i_lms.graph import review

        _run_stage("review", lambda: review.run(
            atoms_path=atoms, edges_path=final, nodes_csv=nodes_csv,
            mermaid_path=graph_mmd, edits_path=edits,
            reviewed_atoms_path=reviewed_atoms,
            reviewed_edges_path=reviewed_edges, report_path=review_report))

    if "freeze" in stages:
        from bachelor_s_project_i_lms.graph import freeze

        resolved_version = version
        if resolved_version is None:
            resolved_version = 1 if dry_run else _next_version()
        _run_stage("freeze", lambda: freeze.run(
            version=resolved_version, dry_run=dry_run,
            reviewed_atoms_path=reviewed_atoms,
            reviewed_edges_path=reviewed_edges,
            atoms_path=atoms, final_edges_path=final, tree_path=tree,
            edits_path=edits, report_path=freeze_report,
            check_db=check_db, course=course, kind=kind))

    print("= pipeline done")
    return {"dataset": dataset, "workdir": str(workdir), "stages": list(stages)}


def _run_stage(name: str, fn) -> None:
    print(f"\n=== [{name}] ===", flush=True)
    started = time.time()
    fn()
    print(f"=== [{name}] done in {time.time() - started:.1f}s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the knowledge-graph pipeline stages in order.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "stages: " + ", ".join(STAGES) + "\n"
            "Set DATABASE_URL, OPENROUTER_API_KEY and NEO4J_* in .env first."
        ),
    )
    parser.add_argument("--pdf", type=Path, help="source PDF (runs the syllabus stage)")
    parser.add_argument("--course-file", type=Path,
                        help="course .md with the root chapters (default: mapped by --dataset)")
    parser.add_argument("--kind", default="textbook", choices=["textbook", "lecture_notes"])
    parser.add_argument("--course", default="", help="course name (default: --dataset)")
    parser.add_argument("--dataset", default="ai-engineering",
                        help="dataset name used for default paths (default: ai-engineering)")
    parser.add_argument("--workdir", type=Path,
                        help="checkpoint directory (default: graph/<dataset>/checkpoints)")
    parser.add_argument("--version", type=int,
                        help="Neo4j graph version (default: next free version)")
    parser.add_argument("--stages", default="all",
                        help="comma-separated stages, or 'all' (default)")
    parser.add_argument("--force", action="store_true",
                        help="clear checkpoint JSONs first (keeps llm_cache/)")
    parser.add_argument("--dry-run", action="store_true",
                        help="run the freeze gate without writing to Neo4j")
    parser.add_argument("--skip-db-check", action="store_true",
                        help="skip the book_chunks provenance check in freeze")
    args = parser.parse_args()

    run_pipeline(
        pdf=args.pdf,
        course_file=args.course_file,
        kind=args.kind,
        course=args.course,
        dataset=args.dataset,
        workdir=args.workdir,
        version=args.version,
        stages=_parse_stages(args.stages),
        force=args.force,
        dry_run=args.dry_run,
        check_db=not args.skip_db_check,
    )


if __name__ == "__main__":
    main()
