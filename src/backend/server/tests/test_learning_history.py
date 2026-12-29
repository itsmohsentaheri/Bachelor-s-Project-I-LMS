import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import learning_history


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    base = tmp_path / ".agent_chats" / "chat-12345" / "documents" / ("a" * 64)
    base.mkdir(parents=True)
    return tmp_path, base


def test_assessment_journal_preserves_questions_and_every_attempt(workspace):
    root, base = workspace
    question = {"question": "Explain a graph", "type": "explanatory", "expected_answer": "A set of nodes"}
    state = {"atoms": {"atom-1": {"test": {"id": "test-1", "questions": [question]}}}}
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "atom_submit",
               "node_id": "atom-1", "test_id": "test-1", "answers": ["My answer"]}
    first = learning_history.begin(request)
    state["atoms"]["atom-1"]["test"] = None
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    learning_history.finish(first, request, {"result": {"score": 75}})
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        action, status, context, response = connection.execute(
            "SELECT action, status, context, response FROM learning_activity").fetchone()
    assert (action, status) == ("atom_submit", "completed")
    assert json.loads(context)["question_answers"] == [{"question": question, "user_answer": "My answer"}]
    assert json.loads(context)["node_id"] == "atom-1"
    assert json.loads(response)["result"]["result"]["score"] == 75


def test_quiz_and_interactive_context_survive_session_changes(workspace):
    root, base = workspace
    quiz_id = "quiz-id-12345678"
    quiz = {"questions": [{"question": "Why?", "type": "explanatory"}]}
    (base / f"quiz-{quiz_id}.json").write_text(json.dumps(quiz), encoding="utf-8")
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "quiz_submit",
               "quiz_id": quiz_id, "answers": ["Because"]}
    activity = learning_history.begin(request)
    (base / f"quiz-{quiz_id}.json").unlink()
    learning_history.finish(activity, request, {"score": 100})
    state = {"teaching_units": {"unit-1": {"interactive": {
        "section": {"title": "Section", "atom_ids": ["atom-1"]},
        "question": {"id": "q1", "question": "How?", "atom_id": "atom-1"}}}}}
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    request = {**request, "action": "interactive_answer", "unit_id": "unit-1", "answer": "Like this"}
    learning_history.begin(request)
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        contexts = [json.loads(row[0]) for row in connection.execute("SELECT context FROM learning_activity ORDER BY id")]
    assert contexts[0]["question_answers"][0]["question"]["question"] == "Why?"
    assert contexts[0]["question_answers"][0]["user_answer"] == "Because"
    assert contexts[1]["interactive"]["section"]["atom_ids"] == ["atom-1"]
    assert contexts[1]["question_answer"]["question"]["question"] == "How?"
    assert contexts[1]["question_answer"]["user_answer"] == "Like this"


def test_failed_request_keeps_user_message(workspace):
    root, _ = workspace
    request = {"chat_id": "chat-12345", "document_id": "a" * 64,
               "messages": [{"role": "user", "content": "A question"}]}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, error=ValueError("Unavailable"))
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        status, saved, error = connection.execute("SELECT status, request, error FROM learning_activity").fetchone()
    assert status == "failed"
    assert json.loads(saved)["messages"][0]["content"] == "A question"
    assert error == "Unavailable"


def test_progress_file_keeps_each_attempt_and_topic_scores(workspace):
    _, base = workspace
    question = {"question": "What is a graph?", "topic": "Graphs", "node_id": "atom-1"}
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "unit_submit",
               "unit_id": "unit-1", "answers": ["answer"]}
    for score in (20, 60, 95):
        (base / "course.json").write_text(json.dumps({"teaching_units": {"unit-1": {
            "assessment": {"questions": [question]}}}}), encoding="utf-8")
        activity = learning_history.begin(request)
        learning_history.finish(activity, request, {"result": {"score": score, "review": [
            {"question": question["question"], "selected": "answer", "score": score}]}})
    progress = json.loads((base / "learning-progress.json").read_text(encoding="utf-8"))
    assert [attempt["score"] for attempt in progress["attempts"]] == [20, 60, 95]
    assert [attempt["questions"][0]["topic"] for attempt in progress["attempts"]] == ["Graphs"] * 3
    assert [attempt["questions"][0]["score"] for attempt in progress["attempts"]] == [20, 60, 95]
