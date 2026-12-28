"""Chunk an uploaded PDF, persist it in PostgreSQL, and build its Neo4j graph."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _configure_console_encoding() -> None:
    """Keep Unicode model output printable in Windows subprocess consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


_configure_console_encoding()


def _die(stage: str, message: str) -> None:
    """Report a structured failure the Node server turns into a JSON error."""
    print("GRAPH_ERROR:" + json.dumps({"stage": stage, "error": message}), file=sys.stderr, flush=True)


def _short(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


_CURRENT_STAGE = "Starting graph processor"
_LOG_PATH: Path | None = None
_RUN_STARTED = time.monotonic()
_STAGE_STARTED = _RUN_STARTED
_STAGE_STARTS = {
    "Checking storage": (6, "Checking the CSV chunk store, PostgreSQL, and Neo4j connections."),
    "Chunking uploaded PDF": (10, "Extracting text and splitting the PDF into chunks."),
    "Embedding and storing PDF chunks": (20, "Generating embeddings with the configured provider."),
    "Extracting course outline": (42, "Finding chapters and course topics."),
    "Creating learning graph": (50, "Building a topic tree from the course outline."),
    "Finding prerequisites": (72, "Finding prerequisite relationships between topics."),
    "Adding topic details": (77, "Adding objectives and source references to each topic."),
    "Building linear reading path": (92, "Walking the topic tree in table-of-contents order."),
    "Building linear graph": (86, "Walking the topic tree in table-of-contents order."),
    "Connecting related topics": (89, "Connecting related topics across chapters."),
    "Checking graph": (93, "Checking graph structure and removing invalid links."),
    "Storing graph in Neo4j": (96, "Uploading the finished graph to Neo4j."),
    "Storing linear course in Neo4j": (98, "Publishing the linear course atoms to Neo4j."),
    "Writing CSV": (99, "Preparing the downloadable CSV."),
    "Writing reading path": (99, "Preparing the downloadable reading path."),
}


def _progress(stage: str, percent: float, message: str) -> None:
    _write_log(f"PROGRESS [{percent:.0f}%] {stage}: {message}")
    print(json.dumps({"event": "progress", "stage": stage, "percent": percent, "message": message}), flush=True)


def _write_log(message: str) -> None:
    """Append a real processing event to this upload's downloadable text log."""
    if _LOG_PATH is None:
        return
    elapsed = max(0, time.monotonic() - _RUN_STARTED)
    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)
    line = (f"{datetime.now(timezone.utc).isoformat(timespec='milliseconds')} UTC "
            f"[+{int(hours):02d}:{int(minutes):02d}:{seconds:06.3f}] {message}\n")
    try:
        with _LOG_PATH.open("a", encoding="utf-8") as log:
            log.write(line)
    except OSError as exc:
        print(f"= could not write graph log: {_short(exc)}", file=sys.stderr, flush=True)


def _timed_call(label: str, callback, *args, **kwargs):
    started = time.monotonic()
    _write_log(f"START {label}")
    try:
        result = callback(*args, **kwargs)
    except Exception as exc:
        _write_log(f"FAILED {label} after {time.monotonic() - started:.3f}s: {_short(exc)}")
        raise
    _write_log(f"DONE {label} in {time.monotonic() - started:.3f}s")
    return result


# ----------------------------- database preflight -----------------------------

def _llm_config_error() -> str | None:
    """Return a message when the LLM endpoint is not configured, else None.

    Text generation and embeddings have independent providers. Only check the
    credentials actually required by the selected sources so a local embedding
    model does not demand Cloudflare credentials.
    """
    source = (os.environ.get("SOURCE") or "cloudflare").strip().lower()
    embedding_source = (os.environ.get("EMBEDDING_SOURCE") or "cloudflare").strip().lower()
    cloudflare_token = (os.environ.get("CLOUDFLARE_AUTH_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    account_id = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or os.environ.get("AGENT_CLOUDFLARE_ACCOUNT_ID") or "").strip()

    if source == "gapgpt":
        if not (os.environ.get("AGENT_API_KEY") or os.environ.get("AGENT_API_TOKEN") or "").strip():
            return "Set AGENT_API_KEY in .env to use GapGPT."
        if not (os.environ.get("AGENT_MODEL") or "").strip():
            return "Set AGENT_MODEL in .env to use GapGPT."
    elif source == "cloudflare":
        if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
            return "Set CLOUDFLARE_ACCOUNT_ID to your actual Cloudflare account ID in .env."
        if not cloudflare_token:
            return "CLOUDFLARE_AUTH_TOKEN is not set in .env. Add your Cloudflare API token and restart the server."
    else:
        return "SOURCE must be either 'gapgpt' or 'cloudflare'."

    if embedding_source == "cloudflare":
        if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
            return "Set CLOUDFLARE_ACCOUNT_ID to your actual Cloudflare account ID in .env."
        if not cloudflare_token:
            return "CLOUDFLARE_AUTH_TOKEN is not set in .env. Add your Cloudflare API token and restart the server."
    elif embedding_source == "gapgpt":
        if not (os.environ.get("AGENT_API_KEY") or os.environ.get("AGENT_API_TOKEN") or "").strip():
            return "Set AGENT_API_KEY in .env to use GapGPT embeddings."
    elif embedding_source != "local":
        return "EMBEDDING_SOURCE must be 'local', 'gapgpt', or 'cloudflare'."
    return None


def _preflight() -> None:
    """Verify the CSV chunk store, optional PostgreSQL, and Neo4j before LLM calls."""
    _stage("Checking storage")
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ModuleNotFoundError:
        pass

    llm_error = _llm_config_error()
    if llm_error:
        _die("Checking LLM configuration", llm_error)
        raise SystemExit(2)

    # Chunks live in CSV files, so PostgreSQL is optional for graph building.
    # It is still used by the web app for uploaded files and event logging.
    from knowledge_graph.db import local_storage
    url = os.environ.get("DATABASE_URL", "").strip()
    if local_storage.enabled():
        try:
            with local_storage.connect() as conn:
                conn.execute("SELECT 1").fetchone()
        except (OSError, sqlite3.Error) as exc:
            _die("Checking database", f"Could not open local storage: {_short(exc)}")
            raise SystemExit(2)
    elif url:
        if not url.startswith(("postgresql://", "postgres://")):
            _die("Checking database", "DATABASE_URL does not look like a PostgreSQL URL.")
            raise SystemExit(2)
        try:
            import psycopg
        except ModuleNotFoundError:
            _die("Checking database", "Python dependency is missing: psycopg. Install the project dependencies with uv sync.")
            raise SystemExit(2)
        try:
            with psycopg.connect(url, connect_timeout=10) as conn:
                conn.execute("SELECT 1").fetchone()
        except psycopg.OperationalError as exc:
            _die("Checking database", f"Could not connect to the database: {_short(exc)} Check DATABASE_URL and that the database is reachable.")
            raise SystemExit(2)
        except psycopg.errors.InsufficientPrivilege:
            _die("Checking database", "The database user cannot access PostgreSQL.")
            raise SystemExit(2)

    try:
        from knowledge_graph.sources import chunk_store
        chunk_store.store_dir().mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _die("Checking chunk storage", f"Could not create the chunk store directory: {_short(exc)}")
        raise SystemExit(2)

    try:
        import tiktoken  # noqa: F401
        import pypdf  # noqa: F401
    except ModuleNotFoundError:
        _die("Preparing PDF chunks", "A PDF processing dependency is missing. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    _preflight_neo4j()

    print(f"= CSV chunk store ready at {chunk_store.store_dir()}", flush=True)


def _preflight_neo4j() -> None:
    """The generated graph is stored in Neo4j, so it must be reachable up front.

    Same fail-fast rule as the chunk store: a bad NEO4J_URI is caught before any
    LLM call is spent, with a message that names the variables to set.
    """
    try:
        import neo4j  # noqa: F401
    except ModuleNotFoundError:
        _die("Checking Neo4j", "Python dependency is missing: neo4j. Install the project dependencies with uv sync.")
        raise SystemExit(2)

    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    try:
        with neo4j_store.open_session() as session:
            _timed_call("Neo4j preflight query (RETURN 1)", lambda: session.run("RETURN 1 AS ok").single())
    except neo4j_store.GraphStoreError as exc:
        _die("Checking Neo4j", str(exc))
        raise SystemExit(2)
    except Exception as exc:  # driver-level errors (auth, protocol, ...)
        _die("Checking Neo4j", f"Neo4j query failed: {_short(exc)}")
        raise SystemExit(2)

    print("= neo4j ok: graph store reachable", flush=True)


def _cleanup_chunk_store(session, source_id: str, atoms: list[dict], version: int,
                         neo4j_store) -> dict:
    """Make the temporary chunk CSV eligible for cleanup after a verified publish."""
    from knowledge_graph.sources import chunk_lifecycle

    try:
        other_ids = neo4j_store.referenced_chunk_ids(
            session, exclude_version=version, source_id=source_id)
    except Exception as exc:
        _write_log(f"Chunk store cleanup skipped: could not verify other graph versions ({_short(exc)})")
        return {"status": "skipped", "reasons": ["could not verify other graph versions"]}
    result = chunk_lifecycle.cleanup_chunks(
        source_id, atoms=atoms, graph_version=version, persisted=True,
        other_active_chunk_ids=other_ids,
    )
    _write_log(f"Chunk store cleanup: {result.get('status')} "
               f"({'; '.join(result.get('reasons') or [])})")
    return result


# ----------------------------- build the graph -----------------------------

def build_graph(pdf_path: Path, csv_path: Path, kind: str, course_name: str,
                mode: str = "knowledge_graph") -> None:
    web_root = Path(__file__).resolve().parent.parent
    project_root = Path(os.environ.get("BACHELOR_PROJECT_DIR", web_root.parents[2])).resolve()
    package_src = project_root / "src" / "agent" / "gen_graph"
    if not (package_src / "knowledge_graph").is_dir():
        bundled_root = web_root / "script" / "Bachelor-s-Project-I-LMS"
        if (bundled_root / "src" / "agent" / "gen_graph" / "knowledge_graph").is_dir():
            project_root = bundled_root
            package_src = project_root / "src" / "agent" / "gen_graph"
    if not (package_src / "knowledge_graph").is_dir():
        raise FileNotFoundError(
            f"Bachelor project package was not found under {project_root}. "
            "Set BACHELOR_PROJECT_DIR to the project folder."
        )
    sys.path.insert(0, str(package_src))

    _preflight()

    from knowledge_graph.stages.stage_00_chunking import chunk_pdf
    from knowledge_graph.stages.stage_01_syllabus import syllabus_extract
    from knowledge_graph.stages.stage_02_retrieval import vector_search
    from knowledge_graph.llm import client as llm_client
    from knowledge_graph.sources import chunk_store
    from knowledge_graph.language import detect_language

    # Event logging appends to the events table; this job only reads chunks, so
    # silence it (same seam the test suite uses).
    llm_client.log_event = lambda **_kwargs: 0
    original_generate = llm_client._cloudflare_generate

    def logged_generate(messages, system):
        started = time.monotonic()
        model = os.environ.get("AGENT_MODEL") if os.environ.get("SOURCE", "cloudflare").lower() == "gapgpt" else os.environ.get("LLM_MODEL", "@cf/openai/gpt-oss-20b")
        _write_log(f"START LLM agent call (provider={os.environ.get('SOURCE', 'cloudflare')}; model={model}; "
                   f"messages={len(messages) + bool(system)})")
        try:
            response = original_generate(messages, system)
        except Exception as exc:
            _write_log(f"FAILED LLM agent call after {time.monotonic() - started:.3f}s: {_short(exc)}")
            raise
        usage = response[1] if isinstance(response, tuple) and len(response) > 1 else {}
        _write_log(f"DONE LLM agent call in {time.monotonic() - started:.3f}s; "
                   f"input_tokens={usage.get('input_tokens', 0)}; output_tokens={usage.get('output_tokens', 0)}; "
                   f"finish_reason={usage.get('finish_reason', 'unknown')}")
        return response

    llm_client._cloudflare_generate = logged_generate

    _stage("Chunking uploaded PDF")
    source_id = chunk_pdf.document_id(pdf_path)
    os.environ["LMS_EVENT_DOCUMENT_ID"] = source_id
    reused_chunks = False

    # The chunk CSV is keyed by the PDF's content fingerprint, so an existing
    # file with embeddings means this exact document was already chunked and
    # embedded (chunk files are written atomically: present = complete).
    # Re-uploads and stage retries then skip straight to the outline.
    if chunk_store.has_stored_chunks(source_id):
        stored_rows = chunk_store.load_chunks(source_id)
        _write_log(f"Reusing {len(stored_rows)} stored chunks for this document "
                   f"(skipping re-chunking and re-embedding).")
        _progress("Chunking uploaded PDF", 18,
                  f"Reusing {len(stored_rows)} chunks stored by a previous upload of this PDF.")
        chunks = [{"content": row.get("content") or ""} for row in stored_rows]
        reused_chunks = True
    else:
        _progress("Chunking uploaded PDF", 12, "Reading PDF pages and extracting text.")
        chunks = chunk_pdf.extract_chunks(
            pdf_path,
            progress_callback=lambda page, total, count: _progress(
                "Chunking uploaded PDF",
                12 + (6 * page / max(total, 1)),
                f"Extracted {count} chunks from page {page} of {total}.",
            ),
        )
    if not chunks:
        raise ValueError("No readable text was found in the PDF. Scanned PDFs need OCR before upload.")
    language = detect_language(chunk["content"] for chunk in chunks)
    if not language:
        raise ValueError("Could not determine the document language from its extracted text. Check the PDF text or enable OCR.")
    os.environ["GRAPH_OUTPUT_LANGUAGE"] = language
    _write_log(f"Detected document language: {language}")
    _progress("Chunking uploaded PDF", 18, f"Extracted {len(chunks)} text chunks from the PDF.")

    _stage("Embedding and storing PDF chunks")
    if reused_chunks:
        # The stored rows already carry embeddings; nothing to embed or write.
        _progress("Embedding and storing PDF chunks", 40,
                  f"Reusing the {len(chunks)} stored chunks and their embeddings.")
    else:
        _progress("Embedding and storing PDF chunks", 20, f"Requesting embeddings for {len(chunks)} chunks.")
        with chunk_store.ChunkWriter(source_id, course_name) as writer:
            for start in range(0, len(chunks), 32):
                batch = chunks[start : start + 32]
                embeddings = _timed_call(
                    f"Embedding batch {start // 32 + 1} ({len(batch)} PDF chunks)",
                    vector_search.embed_many, [chunk["content"] for chunk in batch],
                )
                for chunk, embedding in zip(batch, embeddings):
                    writer.add({**chunk, "embedding": embedding, "provenance": "document"})
                _progress(
                    "Embedding and storing PDF chunks",
                    20 + (20 * min(start + len(batch), len(chunks)) / max(len(chunks), 1)),
                    f"Embedded and saved chunks {min(start + len(batch), len(chunks))} of {len(chunks)} to CSV.",
                )
        print(f"= CSV chunk store saved {len(chunks)} chunks for this PDF", flush=True)
        _progress("Embedding and storing PDF chunks", 40, f"Stored {len(chunks)} chunks with embeddings in CSV.")

    # One shared work directory per upload, regardless of output mode, so the
    # shared Stages 0-5 (chunks, outline, tree, atoms) are reused when the user
    # switches between the knowledge graph and the linear reading path.
    workdir = csv_path.parent / "graph_work" / f"language_{language}_outline_v3"
    workdir.mkdir(parents=True, exist_ok=True)
    course_file = workdir / "course.md"
    completed_dir = workdir / "completed"
    completed_dir.mkdir(parents=True, exist_ok=True)

    def stage_complete(stage: str) -> bool:
        return (completed_dir / f"{stage}.done").is_file()

    def mark_stage_complete(stage: str) -> None:
        (completed_dir / f"{stage}.done").write_text("done\n", encoding="utf-8")
    # Redirect the syllabus LLM cache too (module global, read at call time):
    # without this every upload writes cache files into the repo's courses/cache/.
    syllabus_extract.CACHE_DIR = workdir / "llm_cache" / "syllabus_extract"
    _stage("Extracting course outline")
    if not stage_complete("outline") or not course_file.exists():
        _progress("Extracting course outline", 44, "Reading the PDF outline, table of contents, and chapter headings.")
        syllabus_extract.extract_syllabus(pdf_path, kind, course_name, out_path=course_file)
        mark_stage_complete("outline")
        _progress("Extracting course outline", 48, "Course outline extracted.")
    else:
        _progress("Extracting course outline", 50, "Reusing the saved course outline.")

    from knowledge_graph.stages.stage_03_decomposition import decompose
    from knowledge_graph.stages.stage_04_prerequisites import prereqs
    from knowledge_graph.stages.stage_05_metadata import atom_meta
    from knowledge_graph.sources.source_support import make_semantic_verifier
    from knowledge_graph.stages.stage_06_cross_branch import cross_branch
    from knowledge_graph.stages.stage_07_validation import validate
    from knowledge_graph.stages.stage_08_review_publish import freeze, neo4j_store, review
    checkpoints = workdir / "checkpoints"
    cache = workdir / "llm_cache"
    tree_path = checkpoints / "tree.json"
    atoms_path = checkpoints / "atoms.json"
    edges_path = checkpoints / "edges.json"
    cross_path = checkpoints / "cross_edges.json"
    final_edges_path = checkpoints / "final_edges.json"

    # Per-upload isolation: every stage's run() takes explicit checkpoint paths
    # (tree, edges, atoms, cross edges, final edges, report), so nothing is written
    # into the repository's shared checkpoints. Patch the values the stages read
    # as module globals to this upload's persistent course file and LLM caches.
    decompose.COURSE_FILE = course_file
    decompose.CACHE_DIR = cache / "decompose"
    atom_meta.CACHE_DIR = cache / "atom_meta"
    prereqs.CACHE_DIR = cache / "prereqs"
    cross_branch.CACHE_DIR = cache / "cross_branch"

    # CSV-backed retrieval: decompose and atom_meta search this upload's chunks
    # with the real embedding model, exactly like the CLI pipeline
    # (vector_search.search minus the per-query print noise). atom_meta imports
    # fetch_chunks by value, so both module globals must be patched.
    def _row_to_chunk(row: dict) -> dict:
        return {
            "chunk_id": row["chunk_id"],
            "page": row["page_number"],
            "page_number": row["page_number"],
            "page_index": row.get("page_index"),
            "printed_page_number": row.get("printed_page_number"),
            "text": row["content"],
            "provenance": row.get("provenance", "document"),
            "extraction_metadata": row.get("extraction_metadata"),
        }

    def db_fetch_vector(qvec: list[float], k: int = 8) -> list[dict]:
        rows = _timed_call("Searching this PDF's CSV chunk store", chunk_store.search, source_id, qvec, k)
        return [_row_to_chunk(row) for row in rows]

    def db_fetch(query: str, k: int = 8) -> list[dict]:
        qvec = _timed_call("Embedding graph retrieval query", vector_search.embed, query)
        return db_fetch_vector(qvec, k)

    def db_fetch_by_ids(chunk_ids: list[str]) -> list[dict]:
        rows = chunk_store.fetch(source_id, chunk_ids)
        return [_row_to_chunk(row) for row in rows]

    # The full chunk list is needed per atom (lexical blend + neighbours); build
    # it once per run instead of once per atom.
    _document_chunks_cache: list[dict] | None = None

    def all_document_chunks() -> list[dict]:
        nonlocal _document_chunks_cache
        if _document_chunks_cache is None:
            _document_chunks_cache = [_row_to_chunk(row) for row in chunk_store.load_chunks(source_id)]
        return _document_chunks_cache

    from knowledge_graph.stages.stage_05_metadata.source_retrieval import build_atom_query, hybrid_retrieve

    def retrieve_atom_sources(atom: dict, query_vec: list[float] | None = None) -> list[dict]:
        def semantic_search(query: str, k: int) -> list[dict]:
            if query_vec is not None:
                return db_fetch_vector(query_vec, k)
            return db_fetch(query, k)

        return hybrid_retrieve(
            atom,
            search=semantic_search,
            all_chunks=all_document_chunks(),
            fetch_by_ids=db_fetch_by_ids,
            k=8,
            expand_neighbors=True,
        )

    def embed_atom_queries(atoms: list[dict]) -> dict[str, list[float]]:
        """Batch-embed the pending atoms' retrieval queries: one provider call
        per 32 atoms instead of one embedding round-trip per atom."""
        queries = [build_atom_query(atom) for atom in atoms]
        vectors: list[list[float]] = []
        for start in range(0, len(queries), 32):
            batch = queries[start : start + 32]
            vectors.extend(_timed_call(
                f"Embedding {len(batch)} retrieval queries (batch {start // 32 + 1})",
                vector_search.embed_many, batch,
            ))
        return {atom["temp_id"]: vector for atom, vector in zip(atoms, vectors)}

    decompose.fetch_chunks = db_fetch
    atom_meta.fetch_chunks = db_fetch

    _stage("Creating learning graph")
    graph_progress = {"percent": 50.0}

    def report_graph_chapter(completed: int, total: int, root: str) -> None:
        graph_progress["percent"] = 50 + 22 * completed / max(total, 1)
        _progress(
            "Creating learning graph",
            graph_progress["percent"],
            f"Processed {completed} of {total} chapters. Current chapter: {root}.",
        )

    def report_graph_topic(title: str, depth: int) -> None:
        _progress(
            "Creating learning graph",
            graph_progress["percent"],
            f"Analyzing topic at depth {depth}: {title}.",
        )

    if not stage_complete("tree"):
        decompose.run(
            resume=True,
            tree_path=tree_path,
            progress_callback=report_graph_chapter,
            topic_callback=report_graph_topic,
        )
        mark_stage_complete("tree")
    else:
        _progress("Creating learning graph", 72, "Reusing the saved learning graph tree.")
    _stage("Finding prerequisites")
    if not stage_complete("prerequisites") or not edges_path.exists():
        _progress("Finding prerequisites", 73, "Checking prerequisite links between topics in each chapter.")
        local_edges = prereqs.run(tree_path=tree_path, edges_path=edges_path)
        mark_stage_complete("prerequisites")
        _progress("Finding prerequisites", 76, f"Found {len(local_edges)} prerequisite links.")
    else:
        _progress("Finding prerequisites", 77, "Reusing saved prerequisite relationships.")
    _stage("Adding topic details")
    def _atoms_have_sources(path: Path) -> bool:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return bool(data) and all(
            atom.get("source_passages") or atom.get("source_coverage")
            for atom in data
        )

    if not stage_complete("metadata") or not atoms_path.exists() or not _atoms_have_sources(atoms_path):
        _progress("Adding topic details", 78, "Writing learning objectives and source references for each topic.")

        def report_meta_progress(done: int, total: int, root: str) -> None:
            _progress(
                "Adding topic details",
                78 + 7 * done / max(total, 1),
                f"Annotated {done} of {total} topics. Current chapter: {root}.",
            )

        _tree, n_flagged = atom_meta.run(
            fetch=lambda query: db_fetch(query),
            retrieve=retrieve_atom_sources,
            fetch_by_ids=db_fetch_by_ids,
            document_id=source_id,
            corpus_chunks=all_document_chunks(),
            # The per-atom semantic verifier call is cached on disk so a
            # metadata-stage retry re-verifies for free.
            semantic_verifier=make_semantic_verifier(cache_dir=cache / "source_support"),
            reannotate_missing_sources=True,
            embed_queries=embed_atom_queries,
            progress_callback=report_meta_progress,
            tree_path=tree_path,
            atoms_path=atoms_path,
        )
        mark_stage_complete("metadata")
        n_atoms = len(json.loads(atoms_path.read_text(encoding="utf-8")))
        detail = f"Added objectives and sources to {n_atoms} topics"
        detail += f"; {n_flagged} flagged for review." if n_flagged else "."
        _progress("Adding topic details", 85, detail)
    else:
        _progress("Adding topic details", 86, "Reusing saved topic details.")

    # Two outputs share Stages 0-5. The linear mode walks the topic tree in book
    # order and publishes its atoms (no prerequisite edges) so the tutor can
    # teach them. The knowledge-graph mode also builds the linear graph first:
    # it publishes the atoms without edges, keeps the prerequisite candidates
    # aside, and lets onboarding select the goal-relevant induced subgraph.
    if mode == "linear":
        _stage("Building linear reading path")
        from knowledge_graph.stages.stage_09_linear_traversal import linear

        reading_json = workdir / "reading_path.json"
        if not stage_complete("linear") or not csv_path.exists() or not reading_json.exists():
            _progress("Building linear reading path", 92,
                      "Walking the topic tree in table-of-contents order.")
            steps = linear.run(
                tree_path=tree_path,
                atoms_path=atoms_path,
                json_path=reading_json,
                csv_path=csv_path,
            )
            mark_stage_complete("linear")
            _progress("Writing reading path", 99,
                      f"Built a linear reading path with {len(steps)} steps.")
        else:
            _progress("Writing reading path", 99, "Reusing the saved linear reading path.")

        # The tutor still needs the atom list to teach and test the course, so
        # publish the linear atoms (without prerequisite edges) to Neo4j. A
        # separate marker keeps this version distinct from a knowledge-graph
        # publish of the same PDF.
        _stage("Storing linear course in Neo4j")
        atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
        unique_atoms, _id_map = freeze.dedupe_atoms(atoms)
        with neo4j_store.open_session() as session:
            latest = session.run(
                "MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'}) "
                "RETURN g.mode AS mode ORDER BY g.version DESC LIMIT 1",
                source_id=source_id,
            ).single()
            already_linear = latest is not None and latest["mode"] == "linear"
            if not already_linear:
                version = _timed_call("Neo4j query for next graph version", neo4j_store.next_version, session)
                node_rows, _ = freeze.build_node_rows(unique_atoms, version)
                published = _timed_call(
                    "Writing linear course atoms to Neo4j", neo4j_store.store_graph,
                    session, node_rows, [], version,
                    course=course_name, kind=kind, notes="linear reading path",
                    source_id=source_id, mode="linear",
                )
                mark_stage_complete("neo4j_linear")
                _cleanup_chunk_store(session, source_id, unique_atoms, version, neo4j_store)
                _progress(
                    "Storing linear course in Neo4j",
                    99,
                    f"Stored linear course version {version}: {published['n_nodes']} atoms, "
                    f"{published['n_topics']} chapters.",
                )
            else:
                neo4j_store.bind_source_id(session, source_id)
                _progress("Storing linear course in Neo4j", 99,
                          "This linear course was already stored in Neo4j.")
        return

    # Knowledge-graph uploads start from the linear (table-of-contents) graph.
    # The onboarding interview learns the learner's goal first; the edges are
    # then selected from the prerequisite candidates for the chosen atoms.
    _stage("Building linear graph")
    from knowledge_graph.stages.stage_09_linear_traversal import linear

    reading_json = workdir / "reading_path.json"
    if not stage_complete("linear") or not reading_json.exists():
        _progress("Building linear graph", 86,
                  "Walking the topic tree in table-of-contents order.")
        steps = linear.run(tree_path=tree_path, atoms_path=atoms_path, json_path=reading_json)
        mark_stage_complete("linear")
        _progress("Building linear graph", 88,
                  f"Built a linear reading path with {len(steps)} steps.")
    else:
        _progress("Building linear graph", 88, "Reusing the saved linear reading path.")

    _stage("Connecting related topics")
    if not stage_complete("cross_branch") or not cross_path.exists():
        _progress("Connecting related topics", 89, "Comparing topics across chapters to find related material.")

        def report_cross_progress(done: int, total: int) -> None:
            _progress(
                "Connecting related topics",
                89 + 2 * done / max(total, 1),
                f"Compared {done} of {total} cross-chapter topic pairs.",
            )

        cross_edges, _hist = cross_branch.run(
            embed_fn=vector_search.embed,
            embed_many_fn=vector_search.embed_many,
            atoms_path=atoms_path,
            edges_path=cross_path,
            progress_callback=report_cross_progress,
        )
        mark_stage_complete("cross_branch")
        _progress("Connecting related topics", 91, f"Kept {len(cross_edges)} cross-chapter links.")
    else:
        _progress("Connecting related topics", 91, "Reusing saved cross-topic relationships.")
    _stage("Checking graph")
    if not stage_complete("validation") or not final_edges_path.exists():
        _progress("Checking graph", 93, "Removing cycles and redundant links, then checking coverage.")
        report = validate.run(
            embed_fn=vector_search.embed,
            embed_many_fn=vector_search.embed_many,
            tree_path=tree_path,
            atoms_path=atoms_path,
            local_path=edges_path,
            cross_path=cross_path,
            final_path=final_edges_path,
            report_path=checkpoints / "validation_report.json",
        )
        mark_stage_complete("validation")
        _progress(
            "Checking graph",
            95,
            f"Checked {report['n_atoms']} topics and {report['n_edges_in']} links; "
            f"removed {len(report['cycle_edges_removed'])} cycles and "
            f"{len(report['redundant_edges_removed'])} redundant links.",
        )
    else:
        _progress("Checking graph", 95, "Reusing the validated graph.")

    atoms = json.loads(atoms_path.read_text(encoding="utf-8"))
    edges = json.loads(final_edges_path.read_text(encoding="utf-8"))

    # The generated graph is stored in Neo4j, not in the PostgreSQL database:
    # one frozen (:GraphVersion) per upload, with (:Topic), (:Atom) and edges.
    # Knowledge-graph uploads publish the linear graph first (atoms only). The
    # prerequisite candidates are stored aside as
    # [:CANDIDATE_PREREQUISITE_OF] and are drawn only after onboarding selects
    # the goal-relevant induced subgraph. Stable node ids come from the freeze
    # identity (objective + provenance hash), so re-uploads stay comparable.
    _stage("Storing graph in Neo4j")
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    if not stage_complete("neo4j_linear_graph"):
        unique_atoms, id_map = freeze.dedupe_atoms(atoms)
        with neo4j_store.open_session() as session:
            version = _timed_call("Neo4j query for next graph version", neo4j_store.next_version, session)
            node_rows, _ = freeze.build_node_rows(unique_atoms, version)
            edge_rows = freeze.build_edge_rows(edges, id_map, version)
            # merged duplicates can alias edges: drop resulting self-loops and
            # keep the best edge per pair (the review phase's merge rules)
            edge_rows = freeze.dedupe_edges(
                [e for e in edge_rows if e["from_id"] != e["to_id"]]
            )
            published = _timed_call(
                "Writing linear graph nodes to Neo4j", neo4j_store.store_graph,
                session, node_rows, [], version,
                course=course_name, kind=kind, source_id=source_id,
                mode="knowledge_graph",
            )
            _timed_call(
                "Writing prerequisite candidates to Neo4j", neo4j_store.store_candidate_edges,
                session, node_rows, edge_rows, version,
            )
            _cleanup_chunk_store(session, source_id, unique_atoms, version, neo4j_store)
        mark_stage_complete("neo4j_linear_graph")
        print(f"= stored linear graph in Neo4j: graph version {version} "
              f"({published['n_nodes']} atoms, {len(edge_rows)} prerequisite candidates, "
              f"{published['n_topics']} topics)", flush=True)
        _progress(
            "Storing graph in Neo4j",
            98,
            f"Stored linear graph version {version}: {published['n_nodes']} atoms, "
            f"{len(edge_rows)} prerequisite candidates. Goal-based edges are set after onboarding.",
        )
    else:
        with neo4j_store.open_session() as session:
            neo4j_store.bind_source_id(session, source_id)
        _progress("Storing graph in Neo4j", 99, "This linear graph was already stored in Neo4j.")

    _stage("Writing CSV")
    review.export_nodes_csv(atoms, [], csv_path)
    mark_stage_complete("csv")
    _progress("Writing CSV", 99, f"Wrote {len(atoms)} topics to the linear graph CSV.")


def _stage(value: str) -> None:
    global _CURRENT_STAGE, _STAGE_STARTED
    if _CURRENT_STAGE:
        _write_log(f"END STAGE {_CURRENT_STAGE} after {time.monotonic() - _STAGE_STARTED:.3f}s")
    _CURRENT_STAGE = value
    _STAGE_STARTED = time.monotonic()
    _write_log(f"START STAGE {value}")
    start, message = _STAGE_STARTS.get(value, (5, value))
    _progress(value, start, message)


def main() -> None:
    global _LOG_PATH, _RUN_STARTED, _STAGE_STARTED
    parser = argparse.ArgumentParser(description="Build a graph CSV from an uploaded PDF")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kind", required=True, choices=("textbook", "lecture_notes"))
    parser.add_argument("--name", required=True)
    parser.add_argument("--source-name", default="")
    parser.add_argument("--mode", choices=("knowledge_graph", "linear"),
                        default="knowledge_graph",
                        help="knowledge_graph publishes prerequisites to Neo4j; "
                             "linear writes a table-of-contents reading path")
    args = parser.parse_args()
    _LOG_PATH = args.output.parent / "graph-generation.txt"
    _RUN_STARTED = _STAGE_STARTED = time.monotonic()
    _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    _LOG_PATH.write_text(
        "Graph generation process log\n"
        f"Source file: {args.source_name or args.source.name}\nCourse: {args.name}\n"
        f"Output mode: {args.mode}\nStarted: {datetime.now(timezone.utc).isoformat(timespec='seconds')} UTC\n"
        "Durations are measured from this worker's actual operation timings.\n\n",
        encoding="utf-8",
    )
    try:
        _write_log("Worker started; preparing to validate storage and configuration.")
        _write_log("START STAGE Starting graph processor")
        _progress("Starting graph processor", 5, "PDF received. Starting processing.")
        build_graph(args.source, args.output, args.kind, args.name, args.mode)
        done = ("Linear course ready. Start teaching from the roadmap." if args.mode == "linear"
                else "Graph saved to Neo4j and CSV is ready.")
        _progress("Complete", 100, done)
        _write_log(f"END STAGE {_CURRENT_STAGE} after {time.monotonic() - _STAGE_STARTED:.3f}s")
        _write_log(f"RUN COMPLETE in {time.monotonic() - _RUN_STARTED:.3f}s")
    except SystemExit as exc:
        # Preflight failures (SystemExit(2)) already printed their structured
        # GRAPH_ERROR; propagate the non-zero exit code so the server reports
        # the real reason instead of treating the job as a silent success.
        _write_log(f"RUN STOPPED during {_CURRENT_STAGE} with exit code {exc.code}.")
        raise
    except Exception as exc:
        _write_log(f"RUN FAILED during {_CURRENT_STAGE}: {type(exc).__name__}: {_short(exc)}")
        if isinstance(exc, ModuleNotFoundError):
            message = f"Python dependency is missing: {exc.name}. Install the project dependencies with uv sync."
        elif isinstance(exc, ValueError):
            message = str(exc)
        elif getattr(exc, "status_code", None) in (401, 403):
            provider = (os.environ.get("SOURCE") or "cloudflare").strip().lower()
            message = (f"The {provider} language-model provider rejected the request (HTTP {exc.status_code}). "
                       "Check the configured API key, account access and selected model; "
                       "embeddings and text generation may have different permissions.")
        elif any(token in str(exc).lower() for token in ("cloudflare", "api token", "api key")):
            message = str(exc)
        elif type(exc).__name__ == "RateLimitError" or "429" in str(exc):
            message = (
                "The LLM provider rate-limited the request (429). Wait a minute and retry; "
                "the run resumes from its saved checkpoint."
            )
        elif type(exc).__name__ == "GraphStoreError":
            # neo4j_store.GraphStoreError without importing it here: the graph
            # was rejected (duplicate ids, dangling edge, existing version).
            message = f"The generated graph was rejected by Neo4j storage: {exc}"
        elif "call_llm failed" in str(exc):
            message = "The language model did not return a valid response after retrying." + (" The response reached the output limit; try another model or shorter source excerpts." if "output limit" in str(exc) else " Check the model configuration and try again.")
        else:
            message = "The processing step failed. Check the server logs and API configuration."
        _die(_CURRENT_STAGE, message)
        raise


if __name__ == "__main__":
    main()
