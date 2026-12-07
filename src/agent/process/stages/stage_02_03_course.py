"""Agent-led teaching and assessment for each published graph atom."""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from threading import RLock

from agent_tools import _fetch_chunks, _load_graph, _search_chunks
from process.stages.stage_01_quiz import _complete, _json
from user_path import update_user_path

_LOCK = RLock()


def _path(document_id: str, chat_id: str) -> Path:
    return Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])) / ".agent_chats" / chat_id / "documents" / document_id / "course.json"


def _state(document_id: str, chat_id: str, graph: dict) -> dict:
    path = _path(document_id, chat_id)
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
    else:
        state = {"opening_complete": False, "final_complete": False, "atoms": {}}
    for topic in graph["topics"]:
        state["atoms"].setdefault(topic["node_id"], {"status": "not_started", "attempts": 0})
    return state


def _save(document_id: str, chat_id: str, state: dict) -> None:
    path = _path(document_id, chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="course-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _public(state: dict, graph: dict) -> dict:
    atoms = []
    for topic in graph["topics"]:
        item = state["atoms"][topic["node_id"]]
        atoms.append({"node_id": topic["node_id"], "title": topic["title"],
                      "objective": topic.get("learning_objective") or "",
                      "status": item["status"], "attempts": item.get("attempts", 0),
                      "lesson": item.get("lesson"), "score": item.get("score"),
                      "test": _public_test(item)})
    return {"course": graph.get("course"), "opening_complete": state["opening_complete"],
            "final_complete": state["final_complete"], "atoms": atoms,
            "ready_for_final": bool(atoms) and all(a["status"] == "complete" for a in atoms)}


def _public_test(item: dict) -> dict | None:
    test = item.get("test")
    if not test:
        return None
    return {"id": test["id"], "questions": [
        {"question": q["question"], "options": q["options"]} for q in test["questions"]]}


def read(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        return _public(_state(document_id, chat_id, graph), graph)


def mark_quiz(document_id: str, chat_id: str, final: bool) -> None:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if final:
            state["final_complete"] = True
        else:
            state["opening_complete"] = True
        _save(document_id, chat_id, state)


def _topic(graph: dict, node_id: str) -> dict:
    return next((topic for topic in graph["topics"] if topic["node_id"] == node_id), None) or _missing()


def _missing():
    raise ValueError("Choose an atom from this document's roadmap.")


def _source(document_id: str, topic: dict) -> str:
    refs = topic.get("chunk_ids") or []
    if isinstance(refs, str):
        try:
            refs = json.loads(refs)
        except json.JSONDecodeError:
            refs = [refs]
    chunks = _fetch_chunks(document_id, refs[:8]) if isinstance(refs, list) and refs else []
    if not chunks:
        chunks = _search_chunks(document_id, topic["title"], 5)
    return "\n\n".join(f"[Page {chunk.get('page') or '?'}] {chunk['text']}" for chunk in chunks)[:22000]


def teach(document_id: str, chat_id: str, node_id: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not state["opening_complete"]:
            raise ValueError("Finish the opening quiz before starting the roadmap.")
        source = _source(document_id, topic)
        if not source:
            raise ValueError("No source passages were found for this atom.")
        lesson = _complete(
            "You are a course teaching agent. Teach only the specified atom using the supplied source. "
            "Give a clear explanation, one worked example, a short recap, and page citations. "
            "Do not invent unsupported details. Write plain text with short paragraphs.",
            f"Course: {graph.get('course')}. Atom: {topic['title']}. Objective: {topic.get('learning_objective')}.\n\n{source}", 3000).strip()
        if not lesson:
            raise ValueError("The teaching agent returned an empty lesson.")
        item = state["atoms"][node_id]
        item.update({"lesson": lesson, "status": "taught", "test": None})
        _save(document_id, chat_id, state)
        return _public(state, graph)


def test(document_id: str, chat_id: str, node_id: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        item = state["atoms"][node_id]
        if not item.get("lesson"):
            raise ValueError("Read this atom's explanation before taking its test.")
        if item.get("test"):
            return _public(state, graph)
        source = _source(document_id, topic)
        data = _json(_complete(
            "You are an assessment agent. Create exactly 3 varied multiple-choice questions that check "
            "understanding of this atom. Return JSON only: {questions:[{question:string, "
            "options:{A:string,B:string,C:string,D:string},answer:string,explanation:string}]}. "
            "Each question has one correct answer. Use only the source material.",
            f"Atom: {topic['title']}. Objective: {topic.get('learning_objective')}.\n\n{source}", 2500))
        questions = []
        for q in data.get("questions", []):
            options = q.get("options", {})
            answer = str(q.get("answer", "")).strip().upper()
            if isinstance(q.get("question"), str) and isinstance(options, dict) and all(k in options for k in "ABCD") and answer in "ABCD":
                questions.append({"question": q["question"], "options": {k: str(options[k]) for k in "ABCD"},
                                  "answer": answer, "explanation": str(q.get("explanation", ""))})
        if len(questions) != 3:
            raise ValueError("The test agent could not prepare three valid questions. Please retry.")
        item["test"] = {"id": secrets.token_urlsafe(18), "questions": questions}
        item["status"] = "testing"
        _save(document_id, chat_id, state)
        return _public(state, graph)


def submit(document_id: str, chat_id: str, node_id: str, test_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    _topic(graph, node_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        item = state["atoms"][node_id]
        test_data = item.get("test")
        if not test_data or test_data["id"] != test_id:
            raise ValueError("This atom test is no longer active.")
        questions = test_data["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(str(a).upper() not in "ABCD" for a in answers):
            raise ValueError("Answer every question before submitting the test.")
        review = [{"selected": str(a).upper(), "answer": q["answer"], "explanation": q["explanation"]}
                  for q, a in zip(questions, answers)]
        score = round(100 * sum(r["selected"] == r["answer"] for r in review) / len(review))
        item.update({"score": score, "attempts": item.get("attempts", 0) + 1,
                     "status": "complete" if score >= 80 else "needs_review", "test": None})
        update_user_path(chat_id, document_id, graph["topics"], "Atom test submitted",
                         [{"node_id": node_id, "score": score, "evidence": f"Agent test: {sum(r['selected'] == r['answer'] for r in review)}/{len(review)} correct."}], graph.get("course"))
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": {"score": score, "review": review}}
