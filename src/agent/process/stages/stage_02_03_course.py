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
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from agent_tools import _fetch_chunks, _load_graph, _search_chunks
from process.stages import book_questions, onboarding
from process.stages.stage_02_adaptive_teaching import config as adaptive_config
from process.stages.stage_02_adaptive_teaching import grouping, planner, teacher
from process.stages.stage_01_quiz import _complete
from user_path import update_user_path

_LOCK = RLock()

MIN_ATOM_TEST_SIZE = 3
MAX_ATOM_TEST_SIZE = 15
CHAPTER_QUIZ_SIZE = 5
PASS_SCORE = 80


def _complete_lesson(system: str, user: str, limit: int) -> str:
    """Retry blank structured output with a smaller plain-text lesson prompt."""
    raw = _complete(system, user, limit)
    if raw and raw.strip():
        return raw.strip()

    try:
        request = json.loads(user)
    except (TypeError, json.JSONDecodeError):
        request = {}
    atoms = request.get("atoms") or []
    source = str(request.get("source_passages") or "")[:16000]
    retry_system = (
        "You are a course teaching agent. Write a useful lesson as Markdown, not JSON. "
        "Start with a # title, use ## headings for sections, and use bullet lists for key "
        "ideas or steps when helpful. Teach every listed atom using only the supplied book "
        "passages, include an example when supported, cite supplied page numbers, and do not "
        "add outside facts."
    )
    retry_user = json.dumps({
        "course": request.get("course"),
        "chapter": request.get("chapter"),
        "unit": request.get("unit_title"),
        "atoms_to_teach": atoms,
        "source_passages": source,
    }, ensure_ascii=False)
    retry = _complete(retry_system, retry_user, min(int(limit), 3000))
    if retry and retry.strip():
        return retry.strip()
    raise ValueError("The teaching agent returned no lesson text. Please retry the unit.")


def _repair_lesson(system: str, user: str, raw: str, unit: dict,
                   issue: str, limit: int) -> str:
    """Ask the model to repair an invalid lesson response into the required schema."""
    try:
        request = json.loads(user)
    except (TypeError, json.JSONDecodeError):
        request = {}
    request["draft_lesson"] = str(raw or "")[:16000]
    request["validation_issue"] = str(issue or "The response did not match the lesson schema.")[:500]
    request["required_atom_ids"] = [str(node_id) for node_id in unit.get("atom_ids") or []]
    repair_system = (
        system + " The previous answer failed validation. Return a corrected JSON object only, "
        "matching the required schema exactly. Preserve useful explanations from draft_lesson, "
        "use the supplied source_passages for any missing teaching content, and ensure every "
        "required_atom_id is covered by at least one section. Do not include markdown fences "
        "or text outside the JSON object."
    )
    return _complete(repair_system, json.dumps(request, ensure_ascii=False), limit).strip()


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
    requested = " ".join(str(title or "").split()).casefold()
    for chapter in _chapters_for(state, graph):
        candidate = " ".join(str(chapter.get("title") or "").split()).casefold()
        if candidate == requested:
            return chapter
    available = ", ".join(chapter["title"] for chapter in _chapters_for(state, graph))
    suffix = f" Available chapters: {available}." if available else ""
    raise ValueError("Choose a chapter from this document's roadmap." + suffix)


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
    state.setdefault("teaching_plans", {})
    state.setdefault("teaching_units", {})
    _onboarding_state(state)
    # Linear courses start directly with teaching; there is no opening quiz.
    if _is_linear(graph):
        state["opening_complete"] = True
    for topic in graph["topics"]:
        item = state["atoms"].setdefault(topic["node_id"], {
            "status": "not_started", "attempts": 0, "lesson": None,
            "score": None, "test": None,
        })
        item.setdefault("unit_id", None)
        item.setdefault("expansions", [])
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _adaptive() -> bool:
    return bool(adaptive_config.CONFIG.get("enabled"))


def _profile(state: dict) -> dict:
    return _onboarding_state(state).get("profile") or {}


def _chapter_atom_ids(chapter: dict) -> list[str]:
    return [topic["node_id"] for topic in chapter["atoms"]]


def _unit_prefix(chapter: dict) -> str:
    index = chapter.get("index")
    return f"unit_{int(index) + 1:02d}_" if isinstance(index, int) else "unit_"


def _new_unit() -> dict:
    return {"status": "not_started", "lesson": None, "attempts": 0, "expanded": False,
            "expansions": 0, "started_at": None, "completed_at": None}


def _chapter_started(state: dict, chapter: dict) -> bool:
    prefix = _unit_prefix(chapter)
    for unit_id, unit in (state.get("teaching_units") or {}).items():
        if unit_id.startswith(prefix) and (unit.get("lesson") or unit.get("status") not in (None, "not_started")):
            return True
    return any(state["atoms"][node_id].get("status") not in (None, "not_started")
               for node_id in _chapter_atom_ids(chapter))


def _purge_chapter_units(state: dict, chapter: dict) -> None:
    prefix = _unit_prefix(chapter)
    for unit_id in [unit_id for unit_id in state.get("teaching_units", {}) if unit_id.startswith(prefix)]:
        del state["teaching_units"][unit_id]
    for node_id in _chapter_atom_ids(chapter):
        item = state["atoms"][node_id]
        if item.get("status") in (None, "not_started"):
            item["unit_id"] = None


def _chapter_embeddings(chapter: dict) -> dict | None:
    """Embed title + objective once per chapter; ``None`` when unavailable."""
    atoms = chapter["atoms"]
    if len(atoms) < 2:
        return None
    try:
        from knowledge_graph.stages.stage_02_retrieval import vector_search

        vectors = vector_search.embed_many([grouping.atom_text(atom) for atom in atoms])
    except Exception:
        return None
    if not isinstance(vectors, list) or len(vectors) != len(atoms):
        return None
    return {atom["node_id"]: vector for atom, vector in zip(atoms, vectors)}


def _source_context(document_id: str, chapter: dict) -> dict[str, str]:
    context: dict[str, str] = {}
    for topic in chapter["atoms"]:
        try:
            context[topic["node_id"]] = _source(document_id, topic)
        except Exception:
            context[topic["node_id"]] = ""
    return context


def _ensure_plan(document_id: str, state: dict, graph: dict, chapter: dict,
                 force: bool = False) -> dict | None:
    """Return a reusable plan, rebuild it when safe, or mark it stale."""
    if not _adaptive():
        return None
    title = chapter["title"]
    atom_ids = _chapter_atom_ids(chapter)
    graph_version = graph.get("version")
    revision = planner.profile_revision(_profile(state))
    plans = state.setdefault("teaching_plans", {})
    saved = plans.get(title)
    if saved and not force and planner.plan_is_reusable(saved, atom_ids, graph_version, revision):
        return saved

    started = _chapter_started(state, chapter)
    if started:
        if force:
            raise ValueError("This chapter has already started; its teaching plan cannot be rebuilt.")
        if saved:
            saved["status"] = "stale"
            return saved
        raise ValueError("This chapter has already started; its teaching plan cannot be rebuilt.")
    if saved and not force:
        # A stale plan with nothing started can be rebuilt silently.
        pass

    _purge_chapter_units(state, chapter)
    plan = planner.build_teaching_plan(
        chapter, chapter["atoms"], graph.get("prerequisites") or [],
        _profile(state), {node_id: state["atoms"][node_id] for node_id in atom_ids},
        _source_context(document_id, chapter),
        complete_fn=_complete, embeddings=_chapter_embeddings(chapter),
        all_atom_ids=[topic["node_id"] for topic in graph.get("topics", [])],
        graph_version=graph_version)
    plans[title] = plan
    for unit in plan["units"]:
        state.setdefault("teaching_units", {}).setdefault(unit["unit_id"], _new_unit())
        for node_id in unit["atom_ids"]:
            state["atoms"][node_id]["unit_id"] = unit["unit_id"]
    return plan


def _recompute_unit_status(state: dict, unit: dict) -> None:
    unit_state = (state.get("teaching_units") or {}).get(unit.get("unit_id"))
    if unit_state is None:
        return
    atoms = [state["atoms"][node_id] for node_id in unit.get("atom_ids") or [] if node_id in state["atoms"]]
    if atoms and all(atom.get("status") == "complete" for atom in atoms):
        unit_state["status"] = "complete"
        unit_state["completed_at"] = unit_state.get("completed_at") or _now()
    elif unit_state.get("lesson") or any(atom.get("status") not in (None, "not_started") for atom in atoms):
        unit_state["status"] = "in_progress"
    else:
        unit_state["status"] = "not_started"


def _public_plan(plan: dict | None) -> dict | None:
    if not plan:
        return None
    return {
        "status": plan.get("status"),
        "strategy": plan.get("strategy"),
        "graph_version": plan.get("graph_version"),
        "profile_revision": plan.get("profile_revision"),
        "total_estimated_minutes": plan.get("total_estimated_minutes"),
        "metrics": plan.get("metrics"),
        "stale": plan.get("status") == "stale",
        "fallback_reason": plan.get("fallback_reason"),
    }


def _public_units(state: dict, plan: dict | None) -> list[dict] | None:
    if not plan:
        return None
    units: list[dict] = []
    for unit in plan.get("units") or []:
        unit_state = (state.get("teaching_units") or {}).get(unit.get("unit_id"), {})
        units.append({**unit,
                      "status": unit_state.get("status", "not_started"),
                      "lesson": unit_state.get("lesson"),
                      "expanded": bool(unit_state.get("expanded")),
                      "expansions": unit_state.get("expansions", 0)})
    return units


def _progress(state: dict, graph: dict, atoms: list[dict]) -> dict:
    atoms_complete = sum(1 for atom in atoms if atom["status"] == "complete")
    result = {"units_complete": 0, "units_total": None,
              "atoms_complete": atoms_complete, "atoms_total": len(atoms)}
    plans = state.get("teaching_plans") or {}
    if not _adaptive() or not plans:
        return result
    total = complete = 0
    for chapter in _chapters_for(state, graph):
        plan = plans.get(chapter["title"])
        if not plan:
            continue
        for unit in plan.get("units") or []:
            total += 1
            unit_state = (state.get("teaching_units") or {}).get(unit.get("unit_id"), {})
            if unit_state.get("status") == "complete":
                complete += 1
    result["units_total"] = total
    result["units_complete"] = complete
    return result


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
    prerequisites: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {}
    for edge in graph.get("prerequisites") or []:
        before_id, after_id = edge.get("prerequisite_id"), edge.get("dependent_id")
        if before_id and after_id:
            prerequisites.setdefault(after_id, []).append(edge.get("prerequisite") or before_id)
            dependents.setdefault(before_id, []).append(edge.get("topic") or after_id)
    atoms: list[dict] = []
    chapters: list[dict] = []
    for chapter in _chapters_for(state, graph):
        cstate = state["chapters"].get(chapter["title"], {})
        complete = _chapter_complete(state, chapter)
        unlocked = _chapter_unlocked(state, graph, chapter["index"]) if chapters_mode else True
        chapter_plan = (state.get("teaching_plans") or {}).get(chapter["title"])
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
            "units": _public_units(state, chapter_plan),
            "plan": _public_plan(chapter_plan),
        })
        for topic in chapter["atoms"]:
            item = state["atoms"][topic["node_id"]]
            unit_id = item.get("unit_id")
            unit_state = (state.get("teaching_units") or {}).get(unit_id) if unit_id else None
            lesson = item.get("lesson")
            if lesson is None and unit_state:
                lesson = unit_state.get("lesson")
            expansions = item.get("expansions") or []
            atoms.append({
                "node_id": topic["node_id"],
                "title": topic["title"],
                "objective": topic.get("learning_objective") or "",
                "type": topic.get("type") or "",
                "difficulty_weight": topic.get("difficulty_weight"),
                "estimated_time_min": topic.get("estimated_time_min"),
                "misconceptions": topic.get("misconceptions") or [],
                "source_chunk_ids": topic.get("chunk_ids") or [],
                "prerequisites": prerequisites.get(topic["node_id"], []),
                "dependents": dependents.get(topic["node_id"], []),
                "chapter": chapter["title"],
                "chapter_index": chapter["index"],
                "locked": chapters_mode and not unlocked,
                "status": item["status"],
                "attempts": item.get("attempts", 0),
                "lesson": lesson,
                "score": item.get("score"),
                "test": _public_test(item.get("test")),
                "test_history": item.get("test_history") or [],
                "unit_id": unit_id,
                "expansion": expansions[-1] if expansions else None,
            })
    if chapters_mode:
        ready = bool(chapters) and all(chapter["quiz_complete"] for chapter in chapters)
    else:
        ready = bool(atoms) and all(atom["status"] == "complete" for atom in atoms)
    plans = state.get("teaching_plans") or {}
    stale_chapters = [title for title, plan in plans.items() if plan.get("status") == "stale"]
    return {
        "document_id": graph.get("document_id"),
        "course": graph.get("course"),
        "mode": "linear" if linear else "knowledge_graph",
        "opening_complete": state["opening_complete"],
        "final_complete": state["final_complete"],
        "adaptive": {
            "enabled": _adaptive(),
            "schema_version": adaptive_config.CONFIG.get("schema_version"),
            "stale_reason": ("The teaching plan changed for: " + ", ".join(stale_chapters)
                             if stale_chapters else None),
        },
        "progress": _progress(state, graph, atoms),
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
    word_count = len(re.findall(r"\b[\w'-]+\b", source))
    content_count = (word_count + 149) // 150
    try:
        time_count = (max(0, int(topic.get("estimated_time_min") or 0)) + 4) // 5
    except (TypeError, ValueError):
        time_count = 0
    try:
        difficulty_count = (max(0, int(topic.get("difficulty_weight") or 0)) * 3 + 3) // 4
    except (TypeError, ValueError):
        difficulty_count = 0
    question_count = min(MAX_ATOM_TEST_SIZE, max(
        MIN_ATOM_TEST_SIZE, content_count, time_count, difficulty_count))
    questions = book_questions.build_questions(
        source, book_text, _complete, question_count, topic["title"])
    if len(questions) < MIN_ATOM_TEST_SIZE:
        raise ValueError("The assessment agent could not prepare enough valid questions. Please retry.")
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


def _pages_from_source(source: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\[Page\s+([^\]]+)\]", source or "")))


def _prerequisite_context(graph: dict, state: dict, unit: dict) -> list[dict]:
    unit_atoms = set(unit.get("atom_ids") or [])
    topics = {topic["node_id"]: topic for topic in graph.get("topics", [])}
    titles = {str(topic.get("title") or "").strip(): topic["node_id"] for topic in graph.get("topics", [])}
    context: list[dict] = []
    seen: set[str] = set()
    for edge in graph.get("prerequisites") or []:
        dependent = edge.get("dependent_id") or titles.get(str(edge.get("topic") or "").strip())
        prerequisite = edge.get("prerequisite_id") or titles.get(str(edge.get("prerequisite") or "").strip())
        if dependent not in unit_atoms or prerequisite in unit_atoms or not prerequisite:
            continue
        if prerequisite in seen:
            continue
        seen.add(prerequisite)
        topic = topics.get(prerequisite) or {}
        context.append({
            "title": topic.get("title") or prerequisite,
            "objective": topic.get("learning_objective") or "",
            "status": state["atoms"].get(prerequisite, {}).get("status", "not_started"),
        })
    return context


def _learner_evidence(state: dict, chapter: dict) -> dict:
    profile = _profile(state)
    scores = {node_id: state["atoms"][node_id].get("score")
              for node_id in _chapter_atom_ids(chapter)
              if state["atoms"][node_id].get("score") is not None}
    return {"prior_knowledge": profile.get("prior_knowledge") or "", "scores": scores}


def _unit_sources(document_id: str, graph: dict, unit: dict) -> list[dict]:
    sources: list[dict] = []
    seen: set[str] = set()
    for node_id in unit.get("atom_ids") or []:
        topic = _topic(graph, node_id)
        passages: list[str] = []
        for passage in _source(document_id, topic).split("\n\n"):
            key = passage.strip()
            if not key or key in seen:
                continue
            seen.add(key)
            passages.append(passage)
        source = "\n\n".join(passages)
        sources.append({
            "node_id": node_id,
            "title": topic.get("title") or "",
            "objective": topic.get("learning_objective") or "",
            "source": source,
            "pages": _pages_from_source(source),
        })
    return sources


def teach_unit(document_id: str, chat_id: str, unit_id: str,
               chapter_title: str | None = None, force: bool = False) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not _adaptive():
            raise ValueError("Adaptive teaching is disabled for this course.")
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = None
        # Unit IDs are tied to a chapter plan and remain a reliable lookup when
        # a client submits a chapter title from a stale roadmap snapshot.
        for candidate in _chapters_for(state, graph):
            plan = (state.get("teaching_plans") or {}).get(candidate["title"])
            if plan and planner.unit_by_id(plan, unit_id):
                chapter = candidate
                break
        if chapter is None and chapter_title:
            chapter = _find_chapter(state, graph, chapter_title)
        if chapter is None:
            raise ValueError("Choose a teaching unit from this document's roadmap.")
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        plan = _ensure_plan(document_id, state, graph, chapter)
        unit = planner.unit_by_id(plan, unit_id) if plan else None
        if unit is None:
            raise ValueError("That teaching unit is not part of this chapter's plan.")
        chapter_ids = set(_chapter_atom_ids(chapter))
        known_topics = {topic["node_id"] for topic in graph.get("topics", [])}
        for node_id in unit.get("atom_ids") or []:
            if node_id not in chapter_ids or node_id not in known_topics:
                raise ValueError("This teaching unit references an atom that is no longer available.")
        unit_state = state.setdefault("teaching_units", {}).setdefault(unit_id, _new_unit())
        cached_lesson = unit_state.get("lesson") or {}
        needs_structure_retry = (
            cached_lesson.get("format") == "plain"
            and not unit_state.get("structure_retry_attempted")
        )
        if cached_lesson and not force and not needs_structure_retry:
            _save(document_id, chat_id, state)
            return _public(state, graph)

        atom_sources = _unit_sources(document_id, graph, unit)
        if not any(item["source"].strip() for item in atom_sources):
            raise ValueError("No source passages were found for this unit.")
        system, user, limit = teacher.build_unit_prompt(
            graph.get("course"), chapter["title"], unit, atom_sources,
            _prerequisite_context(graph, state, unit), _learner_evidence(state, chapter))
        raw = _complete_lesson(system, user, limit)
        try:
            lesson, warnings = teacher.parse_lesson(raw, unit)
        except teacher.LessonError as first_error:
            try:
                repaired = _repair_lesson(system, user, raw, unit, str(first_error), limit)
                lesson, warnings = teacher.parse_lesson(repaired, unit)
            except Exception:
                lesson = teacher.plain_lesson(raw, unit)
                warnings = lesson.get("warnings", [])
        lesson["warnings"] = warnings
        lesson["generated_at"] = _now()

        unit_state.update({"lesson": lesson, "status": "in_progress",
                           "attempts": unit_state.get("attempts", 0) + 1,
                           "structure_retry_attempted": lesson.get("format") != "structured",
                           "started_at": unit_state.get("started_at") or _now()})
        for node_id in unit["atom_ids"]:
            item = state["atoms"][node_id]
            item["unit_id"] = unit_id
            if item.get("status") in (None, "not_started"):
                item["status"] = "taught"
            item.setdefault("started_at", _now())
            item["test"] = None
        _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return _public(state, graph)


def teaching_plan(document_id: str, chat_id: str, chapter_title: str,
                  force: bool = False) -> dict:
    graph = _load_graph(document_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not _adaptive():
            raise ValueError("Adaptive teaching is disabled for this course.")
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        _ensure_plan(document_id, state, graph, chapter, force=force)
        _save(document_id, chat_id, state)
        return _public(state, graph)


def teach(document_id: str, chat_id: str, node_id: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    if _adaptive():
        with _LOCK:
            state = _state(document_id, chat_id, graph)
            chapter = _chapter_for(state, graph, node_id)
            chapters_mode = _chapters_mode(state, graph)
            if not chapters_mode:
                raise ValueError("Finish onboarding before starting the course.")
            if chapter is None:
                raise ValueError("This atom is not part of your personalized plan.")
            if not _chapter_unlocked(state, graph, chapter["index"]):
                raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
            plan = _ensure_plan(document_id, state, graph, chapter)
            unit = planner.unit_for_atom(plan, node_id) if plan else None
            _save(document_id, chat_id, state)
        if unit:
            return teach_unit(document_id, chat_id, unit["unit_id"], chapter["title"])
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
        lesson = _complete_lesson(
            "You are a course teaching agent. Teach only the specified atom using the supplied book source. "
            "Give a clear explanation, one worked example, a short recap, and page citations. "
            "Do not use outside knowledge and do not invent unsupported details. "
            "Write plain text with short paragraphs.",
            f"Course: {graph.get('course')}. Chapter: {chapter['title'] if chapter else ''}. "
            f"Atom: {topic['title']}. Objective: {topic.get('learning_objective')}.\n\n{source}", 3000)
        item = state["atoms"][node_id]
        item.update({"lesson": lesson, "status": "taught", "test": None})
        _save(document_id, chat_id, state)
        return _public(state, graph)


def expand_atom(document_id: str, chat_id: str, node_id: str, reason: str = "review") -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with _LOCK:
        state = _state(document_id, chat_id, graph)
        if not _adaptive():
            raise ValueError("Adaptive teaching is disabled for this course.")
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = _chapter_for(state, graph, node_id)
        if chapter is None:
            raise ValueError("This atom is not part of your personalized plan.")
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        item = state["atoms"][node_id]
        assessment = adaptive_config.CONFIG["assessment"]
        threshold = float(assessment["expansion_threshold"])
        score = item.get("score")
        weak = (isinstance(score, (int, float)) and score < threshold) or item.get("status") == "needs_review"
        if not weak:
            raise ValueError("Extra help is only available for atoms that need review.")
        expansions = item.setdefault("expansions", [])
        if len(expansions) >= int(assessment["max_expansions_per_atom"]):
            raise ValueError("This atom already has the maximum number of extra explanations.")
        source = _source(document_id, topic)
        if not source:
            raise ValueError("No source passages were found for this atom.")
        plan = (state.get("teaching_plans") or {}).get(chapter["title"])
        unit = planner.unit_for_atom(plan, node_id) if plan else None
        system, user, limit = teacher.build_expansion_prompt(
            graph.get("course"), chapter["title"], unit, topic, source,
            _prerequisite_context(graph, state, unit) if unit else [],
            score, (reason or "review")[:120])
        raw = _complete(system, user, limit)
        expansion = teacher.parse_expansion(raw, topic)
        expansion["generated_at"] = _now()
        expansions.append(expansion)
        item["expansions"] = expansions[-int(assessment["max_expansions_per_atom"]):]
        unit_id = item.get("unit_id")
        if unit_id:
            unit_state = state.setdefault("teaching_units", {}).setdefault(unit_id, _new_unit())
            unit_state["expanded"] = True
            unit_state["expansions"] = unit_state.get("expansions", 0) + 1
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
        if not item.get("lesson") and not item.get("unit_id"):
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
        review = [{"question": q["question"], "options": q.get("options", {}), "selected": str(a).upper(),
                   "answer": q["answer"], "explanation": q["explanation"]}
                  for q, a in zip(questions, answers)]
        score = round(100 * sum(r["selected"] == r["answer"] for r in review) / len(review))
        attempt = {"score": score, "review": review, "submitted_at": _now()}
        history = item.setdefault("test_history", [])
        history.append(attempt)
        item.update({"score": score, "attempts": item.get("attempts", 0) + 1,
                     "status": "complete" if score >= PASS_SCORE else "needs_review", "test": None})
        update_user_path(chat_id, document_id, graph["topics"], "Atom test submitted",
                         [{"node_id": node_id, "score": score, "evidence": f"Agent test: {sum(r['selected'] == r['answer'] for r in review)}/{len(review)} correct."}], graph.get("course"))
        unit_id = item.get("unit_id")
        if unit_id:
            chapter = _chapter_for(state, graph, node_id)
            plan = (state.get("teaching_plans") or {}).get(chapter["title"]) if chapter else None
            unit = planner.unit_by_id(plan, unit_id) if plan else None
            if unit:
                _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": attempt}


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
