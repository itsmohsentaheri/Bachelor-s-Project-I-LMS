import hashlib
import json
import sqlite3
from contextlib import contextmanager

import pytest

from workers import delete_course


class Result(list):
    def consume(self):
        return None


class Session:
    def __init__(self):
        self.queries = []

    def run(self, query, **params):
        self.queries.append((query, params))
        return Result([{"version": 42}]) if "RETURN g.version" in query else Result()

    def execute_write(self, callback, *args):
        return callback(self, *args)


def test_delete_course_removes_only_matching_records(tmp_path, monkeypatch):
    data = b"sample pdf"
    document_id = hashlib.sha256(data).hexdigest()
    other_id = "b" * 64
    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("LMS_STORAGE", "sqlite")
    monkeypatch.setattr(delete_course, "ROOT", tmp_path)
    session = Session()

    @contextmanager
    def open_session():
        yield session

    monkeypatch.setattr(delete_course.neo4j_store, "open_session", open_session)
    base = tmp_path / ".agent_chats" / "chat-12345"
    (base / "documents" / document_id).mkdir(parents=True)
    (base / "documents" / other_id).mkdir()
    (base / "user_path.json").write_text(json.dumps({"active_document_id": document_id, "documents": {document_id: {}, other_id: {}}}))
    job = tmp_path / ".graph_jobs" / "job-one"
    job.mkdir(parents=True)
    (job / "upload.pdf").write_bytes(data)
    other_job = tmp_path / ".graph_jobs" / "job-two"
    other_job.mkdir()
    (other_job / "upload.pdf").write_bytes(b"other")
    chunks = delete_course.chunk_store.chunk_path(document_id)
    chunks.parent.mkdir(parents=True)
    chunks.write_text("source")
    with delete_course.local_storage.connect() as connection:
        connection.execute("CREATE TABLE chat_files (file_id TEXT, kind TEXT)")
        connection.executemany("INSERT INTO chat_files VALUES (?, 'source')", [("chat-12345",), ("unrelated",)])
        connection.execute("CREATE TABLE events (graph_version INTEGER, learner_id TEXT, payload TEXT)")
        connection.executemany("INSERT INTO events VALUES (?, ?, ?)", [
            (42, None, "{}"), (43, None, "{}"), (None, None, json.dumps({"document_id": document_id})),
        ])
        connection.execute("CREATE TABLE learners (learner_id TEXT, graph_version INTEGER)")
        connection.executemany("INSERT INTO learners VALUES (?, ?)", [("learner-one", 42), ("learner-two", 43)])
        connection.execute("CREATE TABLE node_state (learner_id TEXT, graph_version INTEGER)")
        connection.executemany("INSERT INTO node_state VALUES (?, ?)", [("learner-one", 42), ("learner-two", 43)])
        connection.execute("CREATE TABLE items (graph_version INTEGER)")
        connection.executemany("INSERT INTO items VALUES (?)", [(42,), (43,)])
        connection.execute("CREATE TABLE book_chunks (source_id TEXT)")
        connection.executemany("INSERT INTO book_chunks VALUES (?)", [(document_id,), (other_id,)])
    history = tmp_path / ".local_data" / "learning_history.sqlite3"
    with sqlite3.connect(history) as connection:
        connection.execute("CREATE TABLE learning_activity (document_id TEXT)")
        connection.executemany("INSERT INTO learning_activity VALUES (?)", [(document_id,), (other_id,)])

    delete_course.delete_course(document_id, [])

    assert not (base / "documents" / document_id).exists()
    assert (base / "documents" / other_id).is_dir()
    profile = json.loads((base / "user_path.json").read_text())
    assert profile["active_document_id"] == other_id
    assert list(profile["documents"]) == [other_id]
    assert not job.exists() and other_job.exists() and not chunks.exists()
    with delete_course.local_storage.connect() as connection:
        assert connection.execute("SELECT file_id FROM chat_files").fetchall() == [("unrelated",)]
        assert connection.execute("SELECT graph_version FROM events").fetchall() == [(43,)]
        assert connection.execute("SELECT learner_id FROM learners").fetchall() == [("learner-two",)]
        assert connection.execute("SELECT learner_id FROM node_state").fetchall() == [("learner-two",)]
        assert connection.execute("SELECT graph_version FROM items").fetchall() == [(43,)]
        assert connection.execute("SELECT source_id FROM book_chunks").fetchall() == [(other_id,)]
    with sqlite3.connect(history) as connection:
        assert connection.execute("SELECT document_id FROM learning_activity").fetchall() == [(other_id,)]
    assert any("DETACH DELETE" in query and params["versions"] == [42] for query, params in session.queries)


def test_delete_course_rejects_invalid_identifiers():
    with pytest.raises(ValueError):
        delete_course.delete_course("../outside", [])
    with pytest.raises(ValueError):
        delete_course.delete_course("a" * 64, ["../outside"])


def test_postgres_deletes_dependent_records_and_restores_event_trigger():
    class Postgres:
        def __init__(self):
            self.queries = []

        def execute(self, query, params=()):
            self.queries.append((query, params))
            if "to_regclass" in query:
                return Cursor([(params[0],)])
            if "SELECT learner_id" in query:
                return Cursor([("00000000-0000-0000-0000-000000000001",)])
            if "SELECT EXISTS" in query:
                return Cursor([(True,)])
            return Cursor([])

    class Cursor:
        def __init__(self, rows):
            self.rows = rows

        def fetchone(self):
            return self.rows[0]

        def __iter__(self):
            return iter(self.rows)

    connection = Postgres()
    delete_course._delete_postgres_records(connection, "a" * 64, {"chat-12345"}, [42])
    statements = [query for query, _ in connection.queries]
    disable = statements.index("ALTER TABLE events DISABLE TRIGGER events_no_update_delete")
    delete = next(index for index, query in enumerate(statements) if query.startswith("DELETE FROM events"))
    enable = statements.index("ALTER TABLE events ENABLE TRIGGER events_no_update_delete")
    assert disable < delete < enable
    for table in ("node_state", "items", "learners", "book_chunks", "chat_files"):
        assert any(query.startswith(f"DELETE FROM {table} ") for query in statements)
