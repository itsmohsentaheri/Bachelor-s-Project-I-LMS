"""Durable, chat- and document-scoped learner activity journal."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path


def _directory() -> Path:
    return Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4]))


def _connect():
    directory = _directory() / ".local_data"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "learning_history.sqlite3"
    connection = sqlite3.connect(path, timeout=10)
    os.chmod(path, 0o600)
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("""CREATE TABLE IF NOT EXISTS learning_activity (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        chat_id TEXT NOT NULL, document_id TEXT NOT NULL, action TEXT NOT NULL,
        status TEXT NOT NULL, request TEXT NOT NULL, context TEXT NOT NULL,
        response TEXT, error TEXT)""")
    return connection


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def context_for(request, response=None):
    base = _directory() / ".agent_chats" / request["chat_id"] / "documents" / request["document_id"]
    state = _read_json(base / "course.json")
    context = {key: request[key] for key in ("chapter", "node_id", "unit_id", "test_id", "quiz_id", "question_id", "session_id") if request.get(key)}
    node_id = request.get("node_id")
    chapter = request.get("chapter")
    unit_id = request.get("unit_id")
    if node_id:
        context["atom"] = (state.get("atoms") or {}).get(node_id, {})
    if chapter:
        context["chapter_state"] = (state.get("chapters") or {}).get(chapter, {})
    if unit_id:
        unit_state = (state.get("teaching_units") or {}).get(unit_id, {})
        if request.get("action") == "unit_submit":
            context["test"] = unit_state.get("assessment")
        session = unit_state.get("interactive") or {}
        context["interactive"] = {key: session.get(key) for key in ("section", "section_index", "question", "hint", "session_id")}
        for title, plan in (state.get("teaching_plans") or {}).items():
            unit = next((item for item in plan.get("units", []) if item.get("unit_id") == unit_id), None)
            if unit:
                context["unit"] = unit
                context.setdefault("chapter", title)
                break
    quiz_id = request.get("quiz_id") or (response or {}).get("quiz_id")
    if isinstance(quiz_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{12,80}", quiz_id):
        context["quiz"] = _read_json(base / f"quiz-{quiz_id}.json")
    action = request.get("action", "")
    test = None
    if action in ("quiz_submit", "final_quiz_submit"):
        test = context.get("quiz")
    elif action in ("atom_submit", "socratic_reply"):
        test = context.get("atom", {}).get("test")
    elif action == "unit_submit":
        test = context.get("test")
    elif action in ("chapter_submit", "placement_submit", "placement_nodes_submit"):
        chapter_state = context.get("chapter_state", {})
        test = (chapter_state.get("quiz") if action == "chapter_submit" else
                chapter_state.get("placement") if action == "placement_submit" else
                (chapter_state.get("node_placement") or {}).get("test"))
        if action == "placement_nodes_submit":
            context["node_id"] = (chapter_state.get("node_placement") or {}).get("node_id")
    if test and isinstance(request.get("answers"), list):
        context["question_answers"] = [
            {"question": question, "user_answer": answer}
            for question, answer in zip(test.get("questions", []), request["answers"])
        ]
    elif action == "socratic_reply" and test:
        questions = test.get("questions") or []
        index = test.get("question_index", 0)
        if isinstance(index, int) and 0 <= index < len(questions):
            context["question_answer"] = {"question": questions[index], "phase": test.get("phase"),
                                          "probe": test.get("probe"), "user_answer": request.get("answer")}
    elif action in ("interactive_answer", "interactive_clarify"):
        context["question_answer"] = {"question": context.get("interactive", {}).get("question"),
                                      "user_answer": request.get("answer")}
    return context


def begin(request):
    action = request.get("action") or "chat"
    context = context_for(request)
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO learning_activity (chat_id, document_id, action, status, request, context) VALUES (?, ?, ?, 'started', ?, ?)",
            (request["chat_id"], request["document_id"], action,
             json.dumps(request, ensure_ascii=False), json.dumps(context, ensure_ascii=False)))
        return cursor.lastrowid


def finish(activity_id, request, response=None, error=None):
    context = context_for(request, response) if error is None else {}
    with _connect() as connection:
        connection.execute("UPDATE learning_activity SET status = ?, response = ?, error = ? WHERE id = ?",
                           ("failed" if error else "completed",
                            json.dumps({"result": response, "context_after": context}, ensure_ascii=False) if response is not None else None,
                            str(error) if error else None, activity_id))
        if not error and request.get("action") in ASSESSMENT_ACTIONS:
            _write_progress(connection, request["chat_id"], request["document_id"])


ASSESSMENT_ACTIONS = ("quiz_submit", "final_quiz_submit", "atom_submit", "unit_submit",
                      "chapter_submit", "placement_submit", "placement_nodes_submit", "socratic_reply")


def _write_progress(connection, chat_id, document_id):
    rows = connection.execute(
        "SELECT id, created_at, action, context, response FROM learning_activity "
        "WHERE chat_id = ? AND document_id = ? AND status = 'completed' ORDER BY id",
        (chat_id, document_id)).fetchall()
    attempts = []
    for activity_id, created, action, raw_context, raw_response in rows:
        if action not in ASSESSMENT_ACTIONS or not raw_response:
            continue
        context = json.loads(raw_context)
        response = json.loads(raw_response).get("result") or {}
        result = response.get("result", response)
        if not isinstance(result, dict):
            continue
        review = result.get("review") or []
        score = result.get("score")
        if not isinstance(score, (int, float)) and action == "placement_nodes_submit" and review:
            score = review[0].get("score") if isinstance(review[0], dict) else None
        if not isinstance(score, (int, float)):
            continue
        question_answers = context.get("question_answers") or []
        details = []
        for index, item in enumerate(review):
            if not isinstance(item, dict):
                continue
            question = question_answers[index].get("question", {}) if index < len(question_answers) else {}
            question = question if isinstance(question, dict) else {}
            details.append({"topic": question.get("topic") or context.get("node_id") or context.get("chapter") or "",
                            "node_id": question.get("node_id") or context.get("node_id"),
                            "question": question.get("question") or item.get("question"),
                            "answer": item.get("selected"), "score": item.get("score"),
                            "feedback": item.get("explanation") or item.get("feedback")})
        attempts.append({"id": activity_id, "submitted_at": created, "action": action,
                         "chapter": context.get("chapter"), "node_id": context.get("node_id"),
                         "unit": context.get("unit"), "score": score, "questions": details})
    base = _directory() / ".agent_chats" / chat_id / "documents" / document_id
    base.mkdir(parents=True, exist_ok=True)
    temporary = base / "learning-progress.json.tmp"
    temporary.write_text(json.dumps({"chat_id": chat_id, "document_id": document_id, "attempts": attempts},
                                    ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, base / "learning-progress.json")
