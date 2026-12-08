"""Agent-led teaching and assessment for each published graph atom.

The linear course walks the book chapter by chapter:

* teach every atom in a chapter;
* after each lesson, test the atom (book questions first, generated from the
  book text only when the book has none);
* once every atom in the chapter is complete, quiz the whole chapter;
* only then unlock the next chapter.

Knowledge-graph documents keep the original flow (opening quiz, atom tests,
final quiz) so the two modes can coexist.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from threading import RLock

from agent_tools import _fetch_chunks, _load_graph, _search_chunks
from process.stages import book_questions, onboarding
from process.stages.stage_01_quiz import _complete
from user_path import update_user_path

_LOCK = RLock()

ATOM_TEST_SIZE = 3
CHAPTER_QUIZ_SIZE = 5
PASS_SCORE = 80


def _path(document_id: str, chat_id: str) -> Path:
    return Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])) / ".agent_chats" / chat_id / "documents" / document_id / "course.json"


def _is_linear(graph: dict) -> bool:
    return (graph.get("mode") or "").strip().lower() == "linear"


def _onboarding_state(state: dict) -> dict:
    return state.setdefault("onboarding", {
        "status": "not_started", "messages": [], "profile": {}, "plan": None,
    })


def _onboarding_complete(state: dict) -> bool:
    return _onboarding_state(state).get("status") == "complete"


def _chapters_mode(state: dict, graph: dict) -> bool:
    return _is_linear(graph) or _onboarding_complete(state)


def _chapters_for(state: dict, graph: dict) -> list[dict]:
    """Use the personalized plan when onboarding produced one, else the book order."""
    if _onboarding_complete(state):
        plan = _onboarding_state(state).get("plan") or {}
        atoms_by_id = {topic["node_id"]: topic for topic in graph.get("topics", [])}
        chapters: list[dict] = []
        for item in plan.get("chapters", []):
            atoms = [atoms_by_id[atom_id] for atom_id in item.get("atom_ids", [])
                     if atom_id in atoms_by_id]
            if atoms:
                chapters.append({
                    "title": item.get("title") or f"Phase {len(chapters) + 1}",
                    "index": len(chapters),
                    "atoms": atoms,
                    "why": item.get("why", ""),
                })
        if chapters:
            return chapters
    return _group_chapters(graph)


def _group_chapters(graph: dict) -> list[dict]:
    """Atoms grouped by their parent topic, in table-of-contents order."""
    chapters: list[dict] = []
    by_title: dict[str, dict] = {}
    for topic in graph.get("topics", []):
        title = (topic.get("topic") or "").strip() or "Course"
        chapter = by_title.get(title)
        if chapter is None:
            chapter = {"title": title, "index": len(chapters), "atoms": []}
            by_title[title] = chapter
            chapters.append(chapter)
        chapter["atoms"].append(topic)
    return chapters


def _chapter_for(state: dict, graph: dict, node_id: str) -> dict | None:
    for chapter in _chapters_for(state, graph):
        if any(topic["node_id"] == node_id for topic in chapter["atoms"]):
            return chapter
    return None


def _find_chapter(state: dict, graph: dict, title: str) -> dict:
    for chapter in _chapters_for(state, graph):
        if chapter["title"] == title:
            return chapter
    raise ValueError("Choose a chapter from this document's roadmap.")


def _chapter_unlocked(state: dict, graph: dict, index: int) -> bool:
    """A chapter unlocks only after the previous chapter's quiz is passed."""
    if index <= 0:
        return True
    chapters = _chapters_for(state, graph)
    if index >= len(chapters):
        return False
    previous = state["chapters"].get(chapters[index - 1]["title"], {})
    return bool(previous.get("quiz_complete"))


def _chapter_complete(state: dict, chapter: dict) -> bool:
    return bool(chapter["atoms"]) and all(
        state["atoms"][topic["node_id"]]["status"] == "complete"
        for topic in chapter["atoms"]
    )


def _state(document_id: str, chat_id: str, graph: dict) -> dict:
    path = _path(document_id, chat_id)
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
    else:
        state = {"opening_complete": False, "final_complete": False,
                 "chapters": {}, "atoms": {}}
    state.setdefault("chapters", {})
    state.setdefault("atoms", {})
    _onboarding_state(state)
    # Linear courses start directly with teaching; there is no opening quiz.
    if _is_linear(graph):
        state["opening_complete"] = True
    for topic in graph["topics"]:
        state["atoms"].setdefault(topic["node_id"], {
            "status": "not_started", "attempts": 0, "lesson": None,
            "score": None, "test": None,
        })
    for chapter in _chapters_for(state, graph):
        state["chapters"].setdefault(chapter["title"], {
            "index": chapter["index"], "quiz": None, "quiz_complete": False,
            "score": None, "attempts": 0,
        })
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


def _public_test(test: dict | None) -> dict | None:
    if not test:
        return None
    return {"id": test["id"], "questions": [
        {"question": q["question"], "options": q["options"],
         "origin": q.get("origin", "generated")}
        for q in test["questions"]]}


def _public(state: dict, graph: dict) -> dict:
    linear = _is_linear(graph)
    chapters_mode = _chapters_mode(state, graph)
    onboarding_state = _onboarding_state(state)
    plan = onboarding_state.get("plan") or {}
    atoms: list[dict] = []
    chapters: list[dict] = []
    for chapter in _chapters_for(state, graph):
        cstate = state["chapters"].get(chapter["title"], {})
        complete = _chapter_complete(state, chapter)
        unlocked = _chapter_unlocked(state, graph, chapter["index"]) if chapters_mode else True
        chapters.append({
            "title": chapter["title"],
            "index": chapter["index"],
            "atom_ids": [topic["node_id"] for topic in chapter["atoms"]],
            "why": chapter.get("why", ""),
            "complete": complete,
            "unlocked": unlocked,
            "quiz_ready": complete and not cstate.get("quiz_complete"),
            "quiz_complete": bool(cstate.get("quiz_complete")),
            "score": cstate.get("score"),
            "attempts": cstate.get("attempts", 0),
            "quiz": _public_test(cstate.get("quiz")),
        })
        for topic in chapter["atoms"]:
            item = state["atoms"][topic["node_id"]]
            atoms.append({
                "node_id": topic["node_id"],
                "title": topic["title"],
                "objective": topic.get("learning_objective") or "",
                "chapter": chapter["title"],
                "chapter_index": chapter["index"],
                "locked": chapters_mode and not unlocked,
                "status": item["status"],
                "attempts": item.get("attempts", 0),
                "lesson": item.get("lesson"),
                "score": item.get("score"),
                "test": _public_test(item.get("test")),
            })
    if chapters_mode:
        ready = bool(chapters) and all(chapter["quiz_complete"] for chapter in chapters)
    else:
        ready = bool(atoms) and all(atom["status"] == "complete" for atom in atoms)
    return {
        "course": graph.get("course"),
        "mode": "linear" if linear else "knowledge_graph",
        "opening_complete": state["opening_complete"],
        "final_complete": state["final_complete"],
        "onboarding": {
            "status": "not_needed" if linear else onboarding_state.get("status", "not_started"),
            "messages": onboarding_state.get("messages", []),
            "profile": onboarding_state.get("profile", {}),
            "plan": onboarding_state.get("plan"),
            "skipped": plan.get("skipped", []),
        },
        "atoms": atoms,
        "chapters": chapters,
        "ready_for_final": ready,
    }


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


def _chunk_refs(topic: dict) -> list[str]:
    refs = topic.get("chunk_ids") or []
    if isinstance(refs, str):
        try:
            refs = json.loads(refs)
        except json.JSONDecodeError:
            refs = [refs]
    return refs if isinstance(refs, list) else []


def _source(document_id: str, topic: dict) -> str:
    refs = _chunk_refs(topic)
    chunks = _fetch_chunks(document_id, refs[:8]) if refs else []
    if not chunks:
        chunks = _search_chunks(document_id, topic["title"], 5)
    return "\n\n".join(f"[Page {chunk.get('page') or '?'}] {chunk['text']}" for chunk in chunks)[:22000]


def _chapter_source(document_id: str, chapter: dict) -> str:
    """All passages for a chapter, plus likely end-of-chapter question sections."""
    parts: list[str] = []
    seen: set[str] = set()
    for topic in chapter["atoms"]:
        refs = _chunk_refs(topic)
        if not refs:
            continue
        try:
            chunks = _fetch_chunks(document_id, refs[:8])
        except Exception:
            chunks = []
        for chunk in chunks:
            chunk_id = chunk.get("chunk_id")
            if chunk_id and chunk_id not in seen:
                seen.add(chunk_id)
                parts.append(f"[Page {chunk.get('page') or '?'}] {chunk['text']}")
    try:
        extra = _search_chunks(document_id, f"{chapter['title']} exercises review questions", 8)
    except Exception:
        extra = []
    for chunk in extra:
        chunk_id = chunk.get("chunk_id")
        if chunk_id and chunk_id not in seen:
            seen.add(chunk_id)
            parts.append(f"[Page {chunk.get('page') or '?'}] {chunk['text']}")
    return "\n\n".join(parts)[:30000]


def _atom_questions(document_id: str, topic: dict, chapter: dict | None, linear: bool) -> list[dict]:
    source = _source(document_id, topic)
    book_text = _chapter_source(document_id, chapter) if linear and chapter else source
    questions = book_questions.build_questions(
        source, book_text, _complete, ATOM_TEST_SIZE, topic["title"])
    if len(questions) != ATOM_TEST_SIZE:
        raise ValueError("The assessment agent could not prepare three valid questions. Please retry.")
    return questions


def _chapter_questions(document_id: str, chapter: dict) -> list[dict]:
    source = _chapter_source(document_id, chapter)
    if not source.strip():
        raise ValueError("No source passages were found for this chapter.")
    questions = book_questions.build_questions(
        source, source, _complete, CHAPTER_QUIZ_SIZE, chapter["title"])
    if len(questions) < 3:
        raise ValueError("The assessment agent could not prepare the chapter quiz. Please retry.")
    return questions


def teach(document_id: str, chat_id: str, node_id: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        chapter = _chapter_for(state, graph, node_id)
        chapters_mode = _chapters_mode(state, graph)
        if not chapters_mode:
            raise ValueError("Finish onboarding before starting the course.")
        if chapter is None:
            raise ValueError("This atom is not part of your personalized plan.")
        if chapter and not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        source = _source(document_id, topic)
        if not source:
            raise ValueError("No source passages were found for this atom.")
        lesson = _complete(
            "You are a course teaching agent. Teach only the specified atom using the supplied book source. "
            "Give a clear explanation, one worked example, a short recap, and page citations. "
            "Do not use outside knowledge and do not invent unsupported details. "
            "Write plain text with short paragraphs.",
            f"Course: {graph.get('course')}. Chapter: {chapter['title'] if chapter else ''}. "
            f"Atom: {topic['title']}. Objective: {topic.get('learning_objective')}.\n\n{source}", 3000).strip()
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
        chapter = _chapter_for(state, graph, node_id)
        chapters_mode = _chapters_mode(state, graph)
        if not chapters_mode:
            raise ValueError("Finish onboarding before starting the course.")
        if chapter is None:
            raise ValueError("This atom is not part of your personalized plan.")
        if chapter and not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        item = state["atoms"][node_id]
        if not item.get("lesson"):
            raise ValueError("Read this atom's explanation before taking its test.")
        if item.get("test"):
            return _public(state, graph)
        questions = _atom_questions(document_id, topic, chapter, _is_linear(graph))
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
                     "status": "complete" if score >= PASS_SCORE else "needs_review", "test": None})
        update_user_path(chat_id, document_id, graph["topics"], "Atom test submitted",
                         [{"node_id": node_id, "score": score, "evidence": f"Agent test: {sum(r['selected'] == r['answer'] for r in review)}/{len(review)} correct."}], graph.get("course"))
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": {"score": score, "review": review}}


def chapter_quiz(document_id: str, chat_id: str, chapter_title: str) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        if not _chapter_complete(state, chapter):
            raise ValueError("Complete every atom in this chapter before taking its quiz.")
        cstate = state["chapters"][chapter["title"]]
        if cstate.get("quiz"):
            return _public(state, graph)
        cstate["quiz"] = {"id": secrets.token_urlsafe(18),
                          "questions": _chapter_questions(document_id, chapter)}
        _save(document_id, chat_id, state)
        return _public(state, graph)


def chapter_submit(document_id: str, chat_id: str, chapter_title: str,
                   quiz_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = _find_chapter(state, graph, chapter_title)
        cstate = state["chapters"][chapter["title"]]
        quiz = cstate.get("quiz")
        if not quiz or quiz["id"] != quiz_id:
            raise ValueError("This chapter quiz is no longer active.")
        questions = quiz["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(str(a).upper() not in "ABCD" for a in answers):
            raise ValueError("Answer every question before submitting the chapter quiz.")
        review = [{"selected": str(a).upper(), "answer": q["answer"], "explanation": q["explanation"]}
                  for q, a in zip(questions, answers)]
        score = round(100 * sum(r["selected"] == r["answer"] for r in review) / len(review))
        cstate.update({"score": score, "attempts": cstate.get("attempts", 0) + 1,
                       "quiz_complete": score >= PASS_SCORE, "quiz": None})
        _save(document_id, chat_id, state)
        return {**_public(state, graph),
                "result": {"score": score, "total": len(review), "review": review}}


def onboarding_start(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not ob.get("messages"):
            first = onboarding.start(graph, _complete)
            ob["messages"] = [{"role": "assistant", "content": first["reply"]}]
            ob["status"] = "in_progress"
            _save(document_id, chat_id, state)
        return _public(state, graph)


def onboarding_reply(document_id: str, chat_id: str, message: str) -> dict:
    message = (message or "").strip()
    if not message:
        raise ValueError("Write an answer to continue onboarding.")
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not ob.get("messages"):
            raise ValueError("Start onboarding first.")
        ob["messages"].append({"role": "user", "content": message[:2000]})
        result = onboarding.reply(graph, ob["messages"], _complete)
        ob["messages"].append({"role": "assistant", "content": result["reply"]})
        if result["done"]:
            ob["profile"] = result["profile"]
            ob["plan"] = onboarding.build_plan(graph, result["profile"], _complete)
            ob["status"] = "complete"
        _save(document_id, chat_id, state)
        return _public(state, graph)


def onboarding_build(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not ob.get("profile"):
            raise ValueError("Answer the onboarding questions first.")
        ob["plan"] = onboarding.build_plan(graph, ob["profile"], _complete)
        ob["status"] = "complete"
        _save(document_id, chat_id, state)
        return _public(state, graph)
