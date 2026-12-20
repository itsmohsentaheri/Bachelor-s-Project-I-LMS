"""Local SQLite storage for uploaded files and agent events."""
import os
import sqlite3
from pathlib import Path


def enabled() -> bool:
    return (os.environ.get("LMS_STORAGE") or "postgres").strip().lower() == "sqlite"


def connect():
    root = Path(os.environ.get("BACHELOR_PROJECT_DIR") or Path(__file__).resolve().parents[5])
    directory = root / ".local_data"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(directory / "lms.sqlite3", timeout=10)
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection
