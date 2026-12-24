# src/agent/gen_graph/knowledge_graph/db/events.py
"""Append-only event logging."""
import os
import json
from typing import Optional
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from knowledge_graph.db import local_storage

load_dotenv()


def log_event(
    type: str,
    payload: dict,
    learner_id: Optional[UUID] = None,
    graph_version: Optional[int] = None,
    model_version: Optional[str] = None,
    prompt_version: Optional[str] = None,
) -> int:
    """Insert one row into `events` and return its event_id."""
    document_id = os.environ.get("LMS_EVENT_DOCUMENT_ID")
    if document_id:
        payload = {**payload, "document_id": document_id}
    if local_storage.enabled():
        with local_storage.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS events (event_id INTEGER PRIMARY KEY, type TEXT NOT NULL, payload TEXT NOT NULL, learner_id TEXT, graph_version INTEGER, model_version TEXT, prompt_version TEXT)")
            cursor = conn.execute("INSERT INTO events (type, payload, learner_id, graph_version, model_version, prompt_version) VALUES (?, ?, ?, ?, ?, ?)", (type, json.dumps(payload, ensure_ascii=False), str(learner_id) if learner_id else None, graph_version, model_version, prompt_version))
            return cursor.lastrowid
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set in environment variables.")

    with psycopg.connect(db_url) as conn:
        row = conn.execute(
            """
            INSERT INTO events
                (type, payload, learner_id, graph_version, model_version, prompt_version)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING event_id
            """,
            (type, Jsonb(payload), learner_id, graph_version,
             model_version, prompt_version),
        ).fetchone()
        return row[0]
