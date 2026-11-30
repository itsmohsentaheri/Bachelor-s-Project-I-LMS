"""Run the Bachelor project graph pipeline against one uploaded PDF."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower(), flags=re.UNICODE)


def _hashed_embedding(text: str, dimensions: int = 1024) -> list[float]:
    vector = [0.0] * dimensions
    for token in _tokens(text):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "little")
        vector[value % dimensions] += -1.0 if value & (1 << 63) else 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else vector


def _extract_chunks(pdf_path: Path) -> list[dict]:
    import tiktoken
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    encoder = tiktoken.get_encoding("cl100k_base")
    chunks: list[dict] = []
    serial = 0
    for page_number, page in enumerate(reader.pages, start=1):
        text = " ".join((page.extract_text() or "").split())
        if not text:
            continue
        tokens = encoder.encode(text)
        for offset in range(0, len(tokens), 450):
            part = tokens[offset : offset + 500]
            if not part:
                continue
            serial += 1
            chunks.append({
                "chunk_id": f"upload_p{page_number}_{serial}",
                "page": page_number,
                "text": encoder.decode(part),
            })
    if not chunks:
        raise ValueError("No readable text was found in this PDF.")
    return chunks


def _fetch_chunks(chunks: list[dict], query: str, limit: int = 8) -> list[dict]:
    terms = set(_tokens(query))
    ranked = []
    for chunk in chunks:
        content_terms = set(_tokens(chunk["text"]))
        overlap = len(terms & content_terms)
        ranked.append((overlap, chunk["page"], chunk))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    chosen = [entry[2] for entry in ranked[:limit]]
    return [
        {"chunk_id": item["chunk_id"], "page": item["page"], "text": item["text"]}
        for item in chosen
    ]


def build_graph(pdf_path: Path, csv_path: Path, kind: str, course_name: str) -> None:
    # Graph modules import a SQLAlchemy engine at module load. This job retrieves
    # chunks from its uploaded PDF, so it needs no shared PostgreSQL connection.
    os.environ.setdefault("DATABASE_URL", "sqlite://")
    package_src = Path(__file__).resolve().parent / "script" / "Bachelor-s-Project-I-LMS" / "src"
    if not package_src.is_dir():
        package_src = Path(__file__).resolve().parent.parent / "src"
    sys.path.insert(0, str(package_src))

    from bachelor_s_project_i_lms.graph.syllabus_extract import extract_syllabus
    from bachelor_s_project_i_lms.llm import client as llm_client

    if not os.getenv("DATABASE_URL") or os.getenv("DATABASE_URL") == "sqlite://":
        llm_client.log_event = lambda **_kwargs: 0

    _stage("Reading PDF")
    chunks = _extract_chunks(pdf_path)
    workdir = csv_path.parent / f"{csv_path.stem}_work"
    workdir.mkdir(parents=True, exist_ok=True)
    course_file = workdir / "course.md"
    _stage("Extracting course outline")
    extract_syllabus(pdf_path, kind, course_name, out_path=course_file)

    from bachelor_s_project_i_lms.graph import (
        atom_meta,
        cross_branch,
        decompose,
        prereqs,
        review,
        validate,
    )

    checkpoints = workdir / "checkpoints"
    cache = workdir / "llm_cache"
    tree_path = checkpoints / "tree.json"
    atoms_path = checkpoints / "atoms.json"
    edges_path = checkpoints / "edges.json"
    cross_path = checkpoints / "cross_edges.json"
    final_edges_path = checkpoints / "final_edges.json"

    decompose.COURSE_FILE = course_file
    decompose.CHECKPOINT_PATH = tree_path
    decompose.CACHE_DIR = cache / "decompose"
    prereqs.EDGES_PATH = edges_path
    prereqs.CACHE_DIR = cache / "prereqs"
    atom_meta.ATOMS_PATH = atoms_path
    atom_meta.CACHE_DIR = cache / "atom_meta"
    cross_branch.CROSS_EDGES_PATH = cross_path
    cross_branch.CACHE_DIR = cache / "cross_branch"
    validate.FINAL_EDGES_PATH = final_edges_path
    validate.REPORT_PATH = checkpoints / "validation_report.json"

    decompose.fetch_chunks = lambda query, k=8: _fetch_chunks(chunks, query, k)
    _stage("Creating learning graph")
    decompose.run(resume=False, tree_path=tree_path)
    _stage("Finding prerequisites")
    prereqs.run(tree_path=tree_path, edges_path=edges_path)
    _stage("Adding topic details")
    atom_meta.run(
        fetch=lambda query: _fetch_chunks(chunks, query),
        tree_path=tree_path,
        atoms_path=atoms_path,
    )
    _stage("Connecting related topics")
    cross_branch.run(
        embed_fn=_hashed_embedding,
        atoms_path=atoms_path,
        edges_path=cross_path,
    )
    _stage("Checking graph")
    validate.run(
        embed_fn=_hashed_embedding,
        tree_path=tree_path,
        atoms_path=atoms_path,
        local_path=edges_path,
        cross_path=cross_path,
        final_path=final_edges_path,
        report_path=checkpoints / "validation_report.json",
    )

    _stage("Writing CSV")
    atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
    edges = json.loads(final_edges_path.read_text(encoding="utf-8"))
    review.export_nodes_csv(atoms, edges, csv_path)


_CURRENT_STAGE = "Starting graph processor"


def _stage(value: str) -> None:
    global _CURRENT_STAGE
    _CURRENT_STAGE = value


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a graph CSV from an uploaded PDF")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kind", required=True, choices=("textbook", "lecture_notes"))
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    try:
        build_graph(args.source, args.output, args.kind, args.name)
    except Exception as exc:
        if isinstance(exc, ModuleNotFoundError):
            message = f"Python dependency is missing: {exc.name}. Install the project dependencies with uv sync."
        elif isinstance(exc, ValueError):
            message = str(exc)
        elif "OPENROUTER_API_KEY" in str(exc):
            message = "The server is missing its OPENROUTER_API_KEY configuration."
        else:
            message = "The processing step failed. Check the server logs and API configuration."
        print("GRAPH_ERROR:" + json.dumps({"stage": _CURRENT_STAGE, "error": message}), file=sys.stderr, flush=True)
        raise


if __name__ == "__main__":
    main()
