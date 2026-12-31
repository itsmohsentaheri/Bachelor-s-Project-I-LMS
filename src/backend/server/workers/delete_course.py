"""Delete the durable data associated with one uploaded document."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])).resolve()
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT / "src" / "agent" / "gen_graph"))

from knowledge_graph.sources import chunk_store
from knowledge_graph.db import local_storage
from knowledge_graph.stages.stage_08_review_publish import neo4j_store


def _delete_sqlite_records(connection, document_id, file_ids, versions):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "chat_files" in tables:
        connection.executemany("DELETE FROM chat_files WHERE file_id = ?", [(item,) for item in file_ids])
    if "book_chunks" in tables:
        connection.execute("DELETE FROM book_chunks WHERE source_id = ?", (document_id,))
    learner_ids = []
    if "learners" in tables:
        for version in versions:
            learner_ids.extend(row[0] for row in connection.execute(
                "SELECT learner_id FROM learners WHERE graph_version = ?", (version,)))
    if "events" in tables:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(events)")}
        for version in versions:
            connection.execute("DELETE FROM events WHERE graph_version = ?", (version,))
        if "learner_id" in columns:
            connection.executemany("DELETE FROM events WHERE learner_id = ?", [(item,) for item in learner_ids])
        if "payload" in columns:
            connection.execute("DELETE FROM events WHERE json_valid(payload) AND json_extract(payload, '$.document_id') = ?", (document_id,))
    if "node_state" in tables:
        connection.executemany("DELETE FROM node_state WHERE graph_version = ?", [(version,) for version in versions])
        connection.executemany("DELETE FROM node_state WHERE learner_id = ?", [(item,) for item in learner_ids])
    if "items" in tables:
        connection.executemany("DELETE FROM items WHERE graph_version = ?", [(version,) for version in versions])
    if "learners" in tables:
        connection.executemany("DELETE FROM learners WHERE graph_version = ?", [(version,) for version in versions])


def _delete_postgres_records(connection, document_id, file_ids, versions):
    tables = {name: bool(connection.execute("SELECT to_regclass(%s)", (name,)).fetchone()[0])
              for name in ("chat_files", "book_chunks", "events", "node_state", "items", "learners")}
    learner_ids = []
    if tables["learners"] and versions:
        learner_ids = [row[0] for row in connection.execute(
            "SELECT learner_id FROM learners WHERE graph_version = ANY(%s)", (versions,))]
    if tables["events"]:
        condition = "graph_version = ANY(%s) OR learner_id = ANY(%s::uuid[]) OR payload->>'document_id' = %s"
        params = (versions, learner_ids, document_id)
        has_events = connection.execute(f"SELECT EXISTS (SELECT 1 FROM events WHERE {condition})", params).fetchone()[0]
        if has_events:
            trigger = connection.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = 'events'::regclass "
                "AND tgname = 'events_no_update_delete' AND NOT tgisinternal)"
            ).fetchone()[0]
            if trigger:
                connection.execute("ALTER TABLE events DISABLE TRIGGER events_no_update_delete")
            connection.execute(f"DELETE FROM events WHERE {condition}", params)
            if trigger:
                connection.execute("ALTER TABLE events ENABLE TRIGGER events_no_update_delete")
    if tables["node_state"]:
        connection.execute("DELETE FROM node_state WHERE graph_version = ANY(%s) OR learner_id = ANY(%s::uuid[])", (versions, learner_ids))
    if tables["items"]:
        connection.execute("DELETE FROM items WHERE graph_version = ANY(%s)", (versions,))
    if tables["learners"]:
        connection.execute("DELETE FROM learners WHERE graph_version = ANY(%s)", (versions,))
    if tables["book_chunks"]:
        connection.execute("DELETE FROM book_chunks WHERE source_id = %s", (document_id,))
    if tables["chat_files"]:
        connection.execute("DELETE FROM chat_files WHERE file_id = ANY(%s)", (list(file_ids),))


def _delete_graph(tx, versions):
    tx.run("MATCH (n) WHERE n.graph_version IN $versions DETACH DELETE n", versions=versions).consume()
    tx.run("MATCH (g:GraphVersion) WHERE g.version IN $versions DETACH DELETE g", versions=versions).consume()


def delete_course(document_id, file_ids):
    if not re.fullmatch(r"[a-f0-9]{64}", document_id):
        raise ValueError("Invalid document id")
    if not isinstance(file_ids, list) or any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", item) for item in file_ids):
        raise ValueError("Invalid file ids")

    chats_dir = ROOT / ".agent_chats"
    chat_dirs = list(chats_dir.iterdir()) if chats_dir.is_dir() else []
    related = set(file_ids)
    for chat_dir in chat_dirs:
        if chat_dir.is_dir() and (chat_dir / "documents" / document_id).is_dir():
            related.add(chat_dir.name)

    with neo4j_store.open_session() as session:
        versions = [record["version"] for record in session.run(
            "MATCH (g:GraphVersion {source_id: $source_id}) RETURN g.version AS version", source_id=document_id)]

        if local_storage.enabled():
            with local_storage.connect() as connection:
                _delete_sqlite_records(connection, document_id, related | {document_id}, versions)
        else:
            import psycopg
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as connection:
                _delete_postgres_records(connection, document_id, related | {document_id}, versions)

        history = ROOT / ".local_data" / "learning_history.sqlite3"
        if history.exists():
            with sqlite3.connect(history) as connection:
                if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='learning_activity'").fetchone():
                    connection.execute("DELETE FROM learning_activity WHERE document_id = ?", (document_id,))
                    for table in ("chat_message", "chat_conversation"):
                        if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
                            connection.execute(f"DELETE FROM {table} WHERE document_id = ?", (document_id,))

        for chat_dir in chat_dirs:
            if not chat_dir.is_dir() or chat_dir.is_symlink():
                continue
            path = chat_dir / "documents" / document_id
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            profile_path = chat_dir / "user_path.json"
            if profile_path.is_file():
                record = json.loads(profile_path.read_text(encoding="utf-8"))
                documents = record.get("documents") or {}
                if document_id in documents:
                    del documents[document_id]
                    if not documents:
                        profile_path.unlink()
                    else:
                        if record.get("active_document_id") == document_id:
                            record["active_document_id"] = next(iter(documents))
                        profile_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

        for path in (chunk_store.chunk_path(document_id), chunk_store.archive_path(document_id), ROOT / ".graph_imports" / f"{document_id}.csv"):
            path.unlink(missing_ok=True)
        chunk_store.clear_cache()
        jobs_dir = ROOT / ".graph_jobs"
        if jobs_dir.is_dir():
            for job in jobs_dir.iterdir():
                source = job / "upload.pdf"
                if job.is_dir() and not job.is_symlink() and source.is_file() and hashlib.sha256(source.read_bytes()).hexdigest() == document_id:
                    shutil.rmtree(job)

        if versions:
            session.execute_write(_delete_graph, versions)


if __name__ == "__main__":
    try:
        request = json.load(sys.stdin)
        delete_course(request["document_id"], request.get("file_ids", []))
        print(json.dumps({"ok": True}))
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        sys.exit(1)
