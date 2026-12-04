"""Per-chat learning progress stored as a backend-owned user_path.json file."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

_CHAT_ID = re.compile(r"[A-Za-z0-9_-]{8,80}\Z")
_PROJECT_ROOT = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3])).resolve()
_RECORDS_DIR = _PROJECT_ROOT / ".agent_chats"
_LOCK = RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_path(chat_id: str) -> Path:
    if not isinstance(chat_id, str) or not _CHAT_ID.fullmatch(chat_id):
        raise ValueError("Invalid chat id")
    return _RECORDS_DIR / chat_id / "user_path.json"


def _summarize(record: dict) -> dict:
    topics = record["topics"]
    scored = [item["score"] for item in topics if isinstance(item.get("score"), int)]
    mastered = sum(1 for score in scored if score >= 80)
    total = record["summary"].get("total_topics", len(topics))
    record["summary"].update({
        "assessed_topics": len(scored),
        "mastered_topics": mastered,
        "completion_percent": round(mastered * 100 / total) if total else 0,
        "average_score": round(sum(scored) / len(scored), 1) if scored else None,
    })
    return record


def _new_profile(document_id: str, graph_topics: list[dict], course: str | None) -> dict:
    now = _now()
    profile = {
        "document_id": document_id,
        "course": course or "",
        "created_at": now,
        "updated_at": now,
        "summary": {"total_topics": len(graph_topics), "assessed_topics": 0,
                    "mastered_topics": 0, "completion_percent": 0, "average_score": None},
        "topics": [{"node_id": topic["node_id"], "title": topic["title"], "score": None,
                    "status": "unassessed", "evidence": [], "updated_at": None}
                   for topic in graph_topics],
        "learning_log": [],
    }
    return profile


def _read_or_create(chat_id: str, document_id: str, graph_topics: list[dict], course: str | None) -> tuple[dict, dict]:
    path = _record_path(chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("chat_id") != chat_id:
            raise PermissionError("This chat's learning record belongs to another chat")
    else:
        now = _now()
        record = {"schema_version": 1, "chat_id": chat_id, "created_at": now,
                  "updated_at": now, "active_document_id": document_id, "documents": {}}
    record.setdefault("documents", {})
    profile = record["documents"].get(document_id)
    if profile is None:
        profile = _new_profile(document_id, graph_topics, course)
    known = {item["node_id"] for item in profile.get("topics", [])}
    for topic in graph_topics:
        if topic["node_id"] not in known:
            profile["topics"].append({
                "node_id": topic["node_id"], "title": topic["title"], "score": None,
                "status": "unassessed", "evidence": [], "updated_at": None,
            })
    profile["course"] = course or profile.get("course", "")
    profile["summary"]["total_topics"] = len(profile["topics"])
    _summarize(profile)
    record["active_document_id"] = document_id
    record["documents"][document_id] = profile
    return record, profile


def _write(chat_id: str, record: dict) -> None:
    path = _record_path(chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    record["updated_at"] = _now()
    record["active_document_id"] = record.get("active_document_id")
    active = record.get("documents", {}).get(record["active_document_id"], {})
    active["updated_at"] = record["updated_at"]
    _summarize(active)
    fd, temporary = tempfile.mkstemp(prefix="user_path-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_user_path(chat_id: str, document_id: str, graph_topics: list[dict], course: str | None = None) -> dict:
    """Return this chat's progress file, initialized from its authorized graph."""
    with _LOCK:
        record, profile = _read_or_create(chat_id, document_id, graph_topics, course)
        _write(chat_id, record)
        return {"schema_version": record["schema_version"], "chat_id": chat_id, **profile}


def update_user_path(chat_id: str, document_id: str, graph_topics: list[dict],
                     event: str, topic_updates: list[dict], course: str | None = None) -> dict:
    """Update graph-topic assessments using evidence supplied by the agent."""
    if not isinstance(event, str) or not event.strip():
        raise ValueError("event must be a non-empty string")
    if len(event) > 500 or not isinstance(topic_updates, list) or len(topic_updates) > 50:
        raise ValueError("Learning update exceeds allowed limits")
    topic_map = {item["node_id"]: item for item in graph_topics}
    with _LOCK:
        record, profile = _read_or_create(chat_id, document_id, graph_topics, course)
        records_by_id = {item["node_id"]: item for item in profile["topics"]}
        changed = []
        for update in topic_updates:
            node_id = update.get("node_id")
            score = update.get("score")
            if node_id not in topic_map or not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100:
                raise ValueError("Each update must reference a graph topic and provide a score from 0 to 100")
            evidence = update.get("evidence", "")
            if not isinstance(evidence, str) or len(evidence) > 500:
                raise ValueError("evidence must be a string up to 500 characters")
            topic = records_by_id[node_id]
            topic.update({
                "title": topic_map[node_id]["title"],
                "score": score,
                "status": "mastered" if score >= 80 else ("developing" if score > 0 else "needs_review"),
                "updated_at": _now(),
            })
            if evidence.strip():
                topic["evidence"] = (topic.get("evidence", []) + [evidence.strip()])[-10:]
            changed.append(node_id)
        profile["learning_log"].append({"at": _now(), "event": event.strip(), "topic_ids": changed})
        profile["learning_log"] = profile["learning_log"][-250:]
        record["documents"][document_id] = profile
        _write(chat_id, record)
        return {"schema_version": record["schema_version"], "chat_id": chat_id, **profile}
