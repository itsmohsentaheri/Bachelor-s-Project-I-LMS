"""Select saved course evidence for an explicit learning-context chat request."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from persistence import learning_history


def requested(text: str) -> bool:
    return bool(re.match(r"^\s*\$(?![^\s$]+\$)", text or ""))


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _size(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def _compact(value, limit=8000, list_limit=30):
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + " [truncated]"
    if isinstance(value, list):
        items = [_compact(item, limit, list_limit) for item in value[:list_limit]]
        if len(value) > list_limit:
            items.append(f"[{len(value) - list_limit} more items omitted]")
        return items
    if isinstance(value, dict):
        return {key: _compact(item, limit, list_limit) for key, item in value.items()}
    return value


def _bounded(value, limit):
    for string_limit, list_limit in ((3000, 30), (1200, 12), (400, 5)):
        compact = _compact(value, string_limit, list_limit)
        if _size(compact) <= limit:
            return compact
    return {"omitted": "Saved data exceeds the context limit."}


def build(chat_id: str, document_id: str, question: str, node_id: str = "", unit_id: str = "") -> dict:
    root = learning_history._directory()
    base = root / ".agent_chats" / chat_id / "documents" / document_id
    state = _read(base / "course.json")
    record = _read(root / ".agent_chats" / chat_id / "user_path.json")
    profile = (record.get("documents") or {}).get(document_id, {}) if record.get("chat_id") == chat_id else {}
    terms = set(re.findall(r"[\w\u0600-\u06ff]+", question.lower())) - {
        "the", "and", "what", "was", "how", "did", "question", "test", "score", "quiz", "result", "results", "about", "your", "please",
        "من", "این", "های", "آزمون", "نمره", "سوال", "پرسش"}

    def relevance(item):
        text = json.dumps(item, ensure_ascii=False).lower()
        return sum(1 for term in terms if len(term) > 1 and term in text)

    if not unit_id and node_id:
        unit_id = ((state.get("atoms") or {}).get(node_id) or {}).get("unit_id") or ""
    candidates = []
    for key, unit in (state.get("teaching_units") or {}).items():
        data = {name: unit[name] for name in ("lesson", "interactive_lesson", "interactive", "assessment", "assessment_score", "assessment_review") if name in unit}
        candidates.append({"unit_id": key, **data})
    candidates.sort(key=lambda item: (item["unit_id"] == unit_id, relevance(item)), reverse=True)
    atom = (state.get("atoms") or {}).get(node_id, {}) if node_id else {}

    events = []
    older_events_omitted = 0
    database = root / ".local_data" / "learning_history.sqlite3"
    if database.is_file():
        with sqlite3.connect(database) as connection:
            total = connection.execute(
                "SELECT COUNT(*) FROM learning_activity WHERE chat_id = ? AND document_id = ? "
                "AND status = 'completed' AND action != 'chat'", (chat_id, document_id)).fetchone()[0]
            rows = connection.execute(
                "SELECT id, created_at, action, context, response FROM learning_activity "
                "WHERE chat_id = ? AND document_id = ? AND status = 'completed' AND action != 'chat' "
                "ORDER BY id DESC LIMIT 300", (chat_id, document_id)).fetchall()
            search_terms = sorted((term for term in terms if 3 <= len(term) <= 40), key=len, reverse=True)[:6]
            if search_terms:
                clause = " OR ".join("(context LIKE ? ESCAPE '\\' OR response LIKE ? ESCAPE '\\')" for _ in search_terms)
                parameters = []
                for term in search_terms:
                    escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                    parameters.extend([f'%{escaped}%', f'%{escaped}%'])
                matches = connection.execute(
                    "SELECT id, created_at, action, context, response FROM learning_activity "
                    "WHERE chat_id = ? AND document_id = ? AND status = 'completed' AND action != 'chat' AND ("
                    + clause + ") ORDER BY id DESC LIMIT 100", (chat_id, document_id, *parameters)).fetchall()
                rows = list({row[0]: row for row in [*rows, *matches]}.values())
        older_events_omitted = max(0, total - len(rows))
        for activity_id, created, action, raw_context, raw_response in rows:
            context = json.loads(raw_context or "{}")
            response = (json.loads(raw_response or "{}") or {}).get("result") or {}
            result = response.get("result", response.get("interactive_receipt", response if "score" in response else {})) if isinstance(response, dict) else {}
            events.append({"id": activity_id, "time": created, "action": action,
                           "context": {key: context[key] for key in ("chapter", "node_id", "unit_id", "unit", "question_answers", "question_answer", "quiz", "test_id", "quiz_id") if key in context},
                           "result": result})
    events.sort(key=lambda item: (relevance(item), item["id"]), reverse=True)
    result = {"selected_atom_id": node_id or None, "selected_unit_id": unit_id or None,
              "selected_atom": _bounded(atom, 1800), "profile": _bounded(profile, 2000),
              "learning_log": _bounded(_read(base / "log.json"), 1200), "lessons": [], "activities": [],
              "omitted_lessons": 0, "omitted_activities": older_events_omitted}
    for key, values, budget in (("lessons", candidates, 4800), ("activities", events, 5500)):
        used = 0
        for item in values:
            compact = _bounded(item, min(2600, budget - used))
            size = _size(compact) + 2
            if "omitted" not in compact and used + size <= budget:
                result[key].append(compact)
                used += size
            else:
                result["omitted_" + key] += 1
    return result
