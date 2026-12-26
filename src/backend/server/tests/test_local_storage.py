import os
import subprocess
import sys
from pathlib import Path

from knowledge_graph.db import local_storage
from knowledge_graph.db.events import log_event


def test_local_files_and_events_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("LMS_STORAGE", "sqlite")
    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    root = Path(__file__).resolve().parents[4]
    environment = {**os.environ, "BACHELOR_PROJECT_DIR": str(tmp_path), "LMS_STORAGE": "sqlite", "PYTHONPATH": str(root / "src/agent/gen_graph")}
    script = root / "src/backend/server/workers/stored_files.py"
    original = b"%PDF-1.4\nlocal file\x00"
    subprocess.run([sys.executable, str(script), "put", "test-id", "source", "شبکه.pdf"], input=original, env=environment, check=True)
    result = subprocess.run([sys.executable, str(script), "get", "test-id", "source"], env=environment, capture_output=True, check=True).stdout
    name, contents = result.split(b"\n", 1)
    assert bytes.fromhex(name.decode()).decode() == "شبکه.pdf"
    assert contents == original
    subprocess.run([sys.executable, str(script), "delete", "test-id", "source"], env=environment, check=True)
    missing = subprocess.run([sys.executable, str(script), "get", "test-id", "source"], env=environment, capture_output=True)
    assert missing.returncode == 2
    event_id = log_event("test", {"text": "فارسی"})
    with local_storage.connect() as connection:
        assert connection.execute("SELECT type, payload FROM events WHERE event_id = ?", (event_id,)).fetchone()[0] == "test"


def test_events_record_document_identity(tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("LMS_STORAGE", "sqlite")
    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("LMS_EVENT_DOCUMENT_ID", "a" * 64)
    event_id = log_event("test", {"text": "course data"})
    with local_storage.connect() as connection:
        payload = connection.execute("SELECT payload FROM events WHERE event_id = ?", (event_id,)).fetchone()[0]
    assert json.loads(payload)["document_id"] == "a" * 64
