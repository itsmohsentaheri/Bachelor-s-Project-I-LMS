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
import hashlib
import copy
import logging
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlsplit

from tutor.agent_tools import _fetch_chunks, _load_graph, _search_chunks
from process.stages import book_questions, onboarding
from process.stages.stage_02_adaptive_teaching.course_lock import course_lock
from process.stages.stage_02_adaptive_teaching import config as adaptive_config
from process.stages.stage_02_adaptive_teaching import grouping, planner, teacher, interactive
from process.stages.stage_01_placement.quiz import _complete
from knowledge_graph.language import document_language, teaching_language, teaching_language_context, validate_teaching_language
from persistence.user_path import update_user_path

_transaction = ContextVar("course_transaction", default=None)

MIN_ATOM_TEST_SIZE = 3
PASS_SCORE = 80
UNIT_PASS_SCORE = 70
SOCRATIC_MAX_SCORE = 40
_LOGGER = logging.getLogger(__name__)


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
    if not source.strip():
        raise ValueError("The teaching agent returned no lesson text. Please retry the unit.")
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

    # A provider can return an empty completion for a later unit even after the
    # plain-text retry. Keep the learner moving with the actual retrieved book
    # material; never invent a lesson when the model supplied no content.
    title = str(request.get("unit_title") or request.get("chapter") or "Course lesson").strip()
    persian = teaching_language() == "fa"
    sections = [f"# {title}",
                "عامل آموزشی توضیحی برنگرداند. متن‌های مرتبط از منبع درس در ادامه آمده‌اند." if persian else
                "The teaching agent did not return an explanation. These are the relevant passages retrieved from your course material."]
    for atom in atoms:
        atom_title = str(atom.get("title") or atom.get("node_id") or "Course concept").strip()
        objective = str(atom.get("learning_objective") or "").strip()
        sections.append(f"## {atom_title}")
        if objective:
            sections.append(f"{'هدف یادگیری' if persian else 'Learning objective'}: {objective}")
    if source.strip():
        sections.extend(["## متن‌های مرتبط کتاب" if persian else "## Relevant book passages", source.strip()])
    return "\n\n".join(sections).strip()


def _repair_lesson(user: str, raw: str, unit: dict,
                   issue: str, limit: int) -> str:
    """Ask the model to repair an invalid lesson response into the required schema."""
    try:
        request = json.loads(user)
    except (TypeError, json.JSONDecodeError):
        request = {}
    source = str(request.get("source_passages") or "")[:16000]
    repair_request = {
        "course": request.get("course"),
        "chapter": request.get("chapter"),
        "unit_id": unit.get("unit_id"),
        "unit_title": unit.get("title"),
        "depth": unit.get("teaching_depth"),
        "atoms": request.get("atoms") or [],
        "required_atom_ids": [str(node_id) for node_id in unit.get("atom_ids") or []],
        "validation_issue": str(issue or "The response did not match the lesson schema.")[:400],
        "draft_lesson": str(raw or "")[:10000],
        "source_passages": source,
    }
    repair_system = (
        "Repair the supplied course lesson. Return one valid JSON object only, with keys "
        "unit_id, title, depth, introduction, sections, worked_examples, common_mistakes, "
        "summary, key_takeaways, covered_atom_ids, sources, and limitations. Each section "
        "must have title, atom_ids, content, formulas, examples, and source_refs. Every "
        "required_atom_id must appear in at least one section and in covered_atom_ids. "
        "Preserve useful draft content, correct the validation issue, and use only the "
        "provided source passages. Keep content concise. Do not use Markdown fences or "
        "write anything outside the JSON object."
    )
    return _complete(repair_system, json.dumps(repair_request, ensure_ascii=False), limit).strip()


def _path(document_id: str, chat_id: str) -> Path:
    return Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[5])) / ".agent_chats" / chat_id / "documents" / document_id / "course.json"


def _is_linear(graph: dict) -> bool:
    return (graph.get("mode") or "").strip().lower() == "linear"


def _candidate_edges(graph: dict) -> list[dict]:
    """Prerequisite edges available for goal-based selection.

    Knowledge-graph uploads publish the linear graph first and keep the
    prerequisite candidates on a separate relationship, so the drawn
    ``prerequisites`` stay empty until onboarding completes.
    """
    return graph.get("candidate_prerequisites") or graph.get("prerequisites") or []


def _onboarding_state(state: dict) -> dict:
    return state.setdefault("onboarding", {
        "status": "not_started", "messages": [], "profile": {}, "plan": None,
    })


def _onboarding_complete(state: dict) -> bool:
    return _onboarding_state(state).get("status") == "complete"


def _ensure_placement_eligibility(state: dict, graph: dict) -> bool:
    onboarding_state = _onboarding_state(state)
    if not _onboarding_complete(state) or "placement_eligibility" in onboarding_state:
        return False
    eligibility = onboarding.placement_eligibility(graph, onboarding_state.get("messages") or [], _complete)
    if eligibility is None:
        return False
    onboarding_state["placement_eligibility"] = eligibility
    return True


def _placement_permissions(state: dict, chapter: dict) -> tuple[bool, set[str]]:
    eligibility = _onboarding_state(state).get("placement_eligibility") or {}
    known_chapters = set(eligibility.get("chapters") or [])
    known_nodes = set(eligibility.get("node_ids") or [])
    atoms = chapter.get("atoms") or []
    chapter_allowed = bool(atoms) and all((atom.get("topic") or "").strip() in known_chapters for atom in atoms)
    return chapter_allowed, {atom["node_id"] for atom in atoms if atom["node_id"] in known_nodes}


def _chapters_mode(state: dict, graph: dict) -> bool:
    return _is_linear(graph) or bool(state.get("opening_complete")) or _onboarding_complete(state)


def _scope_excluded(state: dict) -> set[str]:
    return set((state.get("learning_scope") or {}).get("excluded_atom_ids") or [])


def _filter_scoped_chapters(state: dict, chapters: list[dict]) -> list[dict]:
    excluded = _scope_excluded(state)
    result = []
    for chapter in chapters:
        atoms = [topic for topic in chapter["atoms"] if topic["node_id"] not in excluded]
        if atoms:
            result.append({**chapter, "index": len(result), "atoms": atoms})
    return result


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
            return _filter_scoped_chapters(state, chapters)
    return _filter_scoped_chapters(state, _group_chapters(graph))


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
    previous_chapter = chapters[index - 1]
    previous = state["chapters"].get(previous_chapter["title"], {})
    return bool(previous.get("quiz_complete") or _interactive_chapter_complete(state, previous_chapter))


def _chapter_complete(state: dict, chapter: dict) -> bool:
    plan = (state.get("teaching_plans") or {}).get(chapter["title"])
    if plan and plan.get("units"):
        return all((state.get("teaching_units", {}).get(unit["unit_id"]) or {}).get("status") == "complete"
                   for unit in plan["units"])
    return bool(chapter["atoms"]) and all(
        state["atoms"][topic["node_id"]]["status"] == "complete"
        for topic in chapter["atoms"]
    )


def _interactive_chapter_complete(state: dict, chapter: dict) -> bool:
    return False


def _state(document_id: str, chat_id: str, graph: dict) -> dict:
    path = _path(document_id, chat_id)
    transaction = _transaction.get()
    if transaction and transaction.get("path") == path and transaction.get("state") is not None:
        return transaction["state"]
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
    else:
        state = {"opening_complete": False, "final_complete": False,
                 "chapters": {}, "atoms": {}}
    state.setdefault("chapters", {})
    state.setdefault("atoms", {})
    state.setdefault("teaching_plans", {})
    state.setdefault("teaching_units", {})
    for unit_id, unit_state in state["teaching_units"].items():
        session = unit_state.get("interactive")
        if session:
            legacy_id = hashlib.sha256(f"{document_id}:{chat_id}:{unit_id}".encode()).hexdigest()[:24]
            session.setdefault("session_id", "legacy-" + legacy_id)
            session.setdefault("revision", 0)
            session.setdefault("processed_submissions", [])
            lesson = unit_state.get(session.get("lesson_key", "lesson"))
            if lesson and not session.get("lesson_version"):
                session["lesson_version"] = _lesson_version(lesson)
            question = session.get("question")
            if question and not question.get("id"):
                key = f"{session['session_id']}:{session.get('section_index')}:{question.get('question')}"
                question["id"] = hashlib.sha256(key.encode()).hexdigest()[:24]
    if transaction and transaction.get("path") == path:
        transaction["state"] = state
    ob = _onboarding_state(state)
    if ob.get("status") == "complete" and not state.get("learning_scope"):
        explicit_plan = onboarding.explicit_prefix_plan(graph, ob.get("messages") or [])
        if explicit_plan:
            ob["plan"] = explicit_plan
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
    migrated_interactive = False
    for plan in state["teaching_plans"].values():
        for unit in plan.get("units") or []:
            unit_state = state["teaching_units"].get(unit["unit_id"], {})
            session = unit_state.get("interactive") or {}
            lesson = unit_state.get(session.get("lesson_key", "lesson")) or {}
            if session.get("status") == "completed" and lesson.get("validated") and (
                unit_state.get("status") != "complete" or any(
                    state["atoms"].get(node_id, {}).get("status") != "complete" for node_id in unit.get("atom_ids", [])
                )
            ):
                _complete_interactive_unit(state, unit)
                migrated_interactive = True
    recovered_legacy_lesson = False
    for unit_state in (state.get("teaching_units") or {}).values():
        lesson = unit_state.get("lesson") or {}
        if ((lesson.get("provenance") and not teacher.contains_lesson_json(lesson.get("markdown")))
                or lesson.get("format") != "plain"
                or (not lesson.get("warnings") and lesson.get("markdown")
                    and not teacher.contains_lesson_json(lesson.get("markdown")))):
            continue
        sections = lesson.get("sections") or []
        first_section = sections[0] if sections and isinstance(sections[0], dict) else {}
        content = lesson.get("markdown") or first_section.get("content", "")
        if not content:
            continue
        unit = {
            "unit_id": lesson.get("unit_id"),
            "title": lesson.get("title") or first_section.get("title") or "Lesson",
            "teaching_depth": lesson.get("depth") or "standard",
            "atom_ids": lesson.get("covered_atom_ids") or first_section.get("atom_ids") or [],
        }
        try:
            unit_state["lesson"] = teacher.markdown_lesson(content, unit)
            if lesson.get("provenance"):
                unit_state["lesson"]["provenance"] = lesson["provenance"]
                unit_state["lesson"]["warnings"] = lesson.get("warnings") or unit_state["lesson"]["warnings"]
                if "raw_draft" in lesson:
                    unit_state["lesson"]["raw_draft"] = lesson["raw_draft"]
            recovered_legacy_lesson = True
        except teacher.LessonError:
            _LOGGER.exception("Unable to recover cached plain lesson %s as Markdown.", unit.get("unit_id"))
    if recovered_legacy_lesson or migrated_interactive:
        _save(document_id, chat_id, state)
    return state


def _save(document_id: str, chat_id: str, state: dict) -> None:
    path = _path(document_id, chat_id)
    transaction = _transaction.get()
    if transaction and transaction.get("path") == path:
        transaction["state"] = state
        transaction["dirty"] = True
        return
    _write_state(path, state)


def _write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="course-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _lesson_version(lesson: dict) -> str:
    return hashlib.sha256(json.dumps(lesson, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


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
               and state["atoms"][node_id].get("completion_source") != "placement"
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
        chapter, chapter["atoms"], _candidate_edges(graph),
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
    if unit_state.get("status") == "complete" or unit_state.get("assessment_passed"):
        unit_state["status"] = "complete"
        unit_state["completed_at"] = unit_state.get("completed_at") or _now()
    elif any(atom.get("status") not in (None, "not_started") for atom in atoms):
        unit_state["status"] = "in_progress"
    else:
        unit_state["status"] = "not_started"


def _complete_interactive_unit(state: dict, unit: dict) -> None:
    for node_id in unit.get("atom_ids") or []:
        item = state["atoms"].get(node_id)
        if item is not None and item.get("status") != "complete":
            item.update({"status": "complete", "completion_source": "interactive", "test": None})
    unit_state = (state.get("teaching_units") or {}).get(unit.get("unit_id"))
    if unit_state is not None:
        unit_state["status"] = "complete"
    _recompute_unit_status(state, unit)


def _unit_locked(state: dict, plan: dict | None, unit_id: str | None) -> bool:
    if not plan or not unit_id:
        return False
    for unit in plan.get("units") or []:
        if unit.get("unit_id") == unit_id:
            return False
        if (state.get("teaching_units", {}).get(unit.get("unit_id")) or {}).get("status") != "complete":
            return True
    return False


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
                      "locked": _unit_locked(state, plan, unit.get("unit_id")),
                      "lesson": unit_state.get("lesson"),
                      "expanded": bool(unit_state.get("expanded")),
                      "expansions": unit_state.get("expansions", 0),
                      "assessment": _public_test(unit_state.get("assessment")),
                      "assessment_score": unit_state.get("assessment_score"),
                      "assessment_review": unit_state.get("assessment_review"),
                      "interactive": _public_interactive(unit_state.get("interactive"))})
    return units


def _public_interactive(session: dict | None) -> dict | None:
    if not session:
        return None
    question = session.get("question") or {}
    return {"status": session["status"], "language": session["language"],
            "session_id": session.get("session_id"), "revision": session.get("revision", 0),
            "question_id": question.get("id"),
            "blueprint": session["blueprint"], "section_index": session["section_index"],
            "section_count": session["section_count"], "section": session.get("section"),
            "question": question.get("question"), "feedback": session.get("feedback"),
            "hint": session.get("hint")}


def session_language(document_id: str, chat_id: str, unit_id: str = "", node_id: str = "") -> str | None:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if not unit_id and node_id:
            unit_id = (state.get("atoms", {}).get(node_id) or {}).get("unit_id") or ""
        session = (state.get("teaching_units", {}).get(unit_id) or {}).get("interactive") or {}
        return validate_teaching_language(session.get("language"))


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


def _socratic_eligible(item: dict) -> bool:
    history = item.get("test_history") or []
    if not history:
        return False
    latest = history[-1]
    score = latest.get("score")
    return latest.get("mode", "standard") == "standard" and isinstance(score, (int, float)) and score <= SOCRATIC_MAX_SCORE


def _public_test(test: dict | None) -> dict | None:
    if not test:
        return None
    if test.get("mode") == "socratic":
        index = int(test.get("question_index", 0))
        questions = test.get("questions") or []
        current = questions[index] if index < len(questions) else {}
        return {
            "id": test["id"], "mode": "socratic", "phase": test.get("phase", "question"),
            "question_index": index, "question_count": len(questions),
            "question": current.get("question", ""), "probe": test.get("probe", ""),
            "feedback": test.get("feedback", ""), "current_answer": test.get("current_answer", ""),
            "dialogue": test.get("dialogue", []),
        }
    return {"id": test["id"], "questions": [
        {"question": q["question"], "type": q.get("type", "multiple_choice"), "options": q.get("options", {}),
         "origin": q.get("origin", "generated")}
        for q in test["questions"]]}


def _review_answer(question: dict, answer: Any) -> dict:
    selected = str(answer or "").strip()
    if question.get("type") == "explanatory":
        try:
            grade = _json_response(_complete(
                "You are a fair learning-assessment grader. Accept any answer that demonstrates the expected concept, including different wording or valid alternative examples. Return JSON only: {score: integer 0-100, feedback: short string}.",
                json.dumps({"question": question["question"], "expected_answer": question.get("expected_answer", ""),
                            "learner_answer": selected}, ensure_ascii=False), 500))
            score = max(0, min(100, int(grade.get("score", 0))))
            feedback = str(grade.get("feedback", ""))
        except Exception:
            score, feedback = 0, "The answer could not be scored reliably. Please retake the assessment."
        return {"question": question["question"], "type": "explanatory", "selected": selected,
                "answer": question.get("expected_answer", ""), "correct": score >= 60,
                "score": score, "explanation": feedback or question.get("explanation", "")}
    selected = selected.upper()
    correct = selected == question.get("answer")
    return {"question": question["question"], "type": "multiple_choice", "options": question.get("options", {}),
            "selected": selected, "answer": question.get("answer", ""), "correct": correct,
            "score": 100 if correct else 0, "explanation": question.get("explanation", "")}


def _public(state: dict, graph: dict) -> dict:
    linear = _is_linear(graph)
    chapters_mode = _chapters_mode(state, graph)
    onboarding_state = _onboarding_state(state)
    plan = onboarding_state.get("plan") or {}
    chapters_for = _chapters_for(state, graph)
    # Knowledge-graph courses start as a linear graph: no edges are drawn until
    # onboarding has learned the learner's goal. The goal-relevant induced
    # subgraph is then drawn from the prerequisite candidates, so only edges
    # between atoms the learner will actually study are exposed.
    selected_ids = {topic["node_id"] for chapter in chapters_for for topic in chapter["atoms"]}
    prerequisites: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {}
    if linear or _onboarding_complete(state):
        for edge in _candidate_edges(graph):
            before_id, after_id = edge.get("prerequisite_id"), edge.get("dependent_id")
            if before_id and after_id and before_id in selected_ids and after_id in selected_ids:
                prerequisites.setdefault(after_id, []).append(edge.get("prerequisite") or before_id)
                dependents.setdefault(before_id, []).append(edge.get("topic") or after_id)
    atoms: list[dict] = []
    chapters: list[dict] = []
    for chapter in chapters_for:
        cstate = state["chapters"].get(chapter["title"], {})
        complete = _chapter_complete(state, chapter)
        unlocked = _chapter_unlocked(state, graph, chapter["index"]) if chapters_mode else True
        chapter_plan = (state.get("teaching_plans") or {}).get(chapter["title"])
        placement_chapter, placement_nodes = _placement_permissions(state, chapter)
        chapters.append({
            "title": chapter["title"],
            "index": chapter["index"],
            "atom_ids": [topic["node_id"] for topic in chapter["atoms"]],
            "why": chapter.get("why", ""),
            "complete": complete,
            "unlocked": unlocked,
            "quiz_ready": complete and not cstate.get("quiz_complete") and not _interactive_chapter_complete(state, chapter),
            "quiz_required": not _interactive_chapter_complete(state, chapter),
            "quiz_complete": bool(cstate.get("quiz_complete")),
            "score": cstate.get("score"),
            "attempts": cstate.get("attempts", 0),
            "quiz": _public_test(cstate.get("quiz")),
            "placement_allowed": placement_chapter,
            "placement_node_ids": sorted(placement_nodes),
            "placement": _public_test(cstate.get("placement")) if placement_chapter else None,
            "placement_passed": bool(cstate.get("placement_passed")),
            "node_placement": {
                "active": bool(placement_nodes and cstate.get("node_placement", {}).get("active")),
                "blocked_id": cstate.get("node_placement", {}).get("blocked_id") if placement_nodes else None,
                "node_id": cstate.get("node_placement", {}).get("node_id") if placement_nodes else None,
                "test": _public_test(cstate.get("node_placement", {}).get("test")) if placement_nodes else None,
            },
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
                "related_resources": topic.get("related_resources") or [],
                "source_coverage": topic.get("source_coverage"),
                "prerequisites": prerequisites.get(topic["node_id"], []),
                "dependents": dependents.get(topic["node_id"], []),
                "chapter": chapter["title"],
                "chapter_index": chapter["index"],
                "locked": chapters_mode and (not unlocked or _unit_locked(state, chapter_plan, unit_id)),
                "status": item["status"],
                "attempts": item.get("attempts", 0),
                "lesson": lesson,
                "score": item.get("score"),
                "socratic_eligible": _socratic_eligible(item),
                "test": _public_test(item.get("test")),
                "test_history": item.get("test_history") or [],
                "unit_id": unit_id,
                "expansion": expansions[-1] if expansions else None,
                "excluded": False,
            })
    excluded_ids = _scope_excluded(state)
    skipped_by_id = {item.get("atom_id"): item for item in plan.get("skipped", []) if isinstance(item, dict)} if _onboarding_complete(state) else {}
    excluded_ids |= set(skipped_by_id) - selected_ids
    excluded_atoms = [
        {"node_id": topic["node_id"], "title": topic["title"],
         "topic": topic.get("topic") or "Course",
         "reason": ((state.get("learning_scope") or {}).get("reason") if topic["node_id"] in _scope_excluded(state) else skipped_by_id.get(topic["node_id"], {}).get("reason")) or "Outside the learner's requested scope."}
        for topic in graph.get("topics", []) if topic["node_id"] in excluded_ids
    ]
    if chapters_mode:
        ready = bool(chapters) and all(chapter["quiz_complete"] or not chapter["quiz_required"] for chapter in chapters)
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
        "excluded_atoms": excluded_atoms,
        "learning_scope": state.get("learning_scope"),
        "chapters": chapters,
        "ready_for_final": ready,
    }


def read(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if not _is_linear(graph) and _ensure_placement_eligibility(state, graph):
            _save(document_id, chat_id, state)
        return _public(state, graph)


def graph_view(document_id: str, chat_id: str) -> dict:
    """Return stored graph entities with the teaching runtime's current state."""
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    graph = _load_graph(document_id)
    with neo4j_store.open_session() as session:
        records = session.run(
            "MATCH (a:Atom {graph_version: $version})-[:IN_TOPIC]->"
            "(t:Topic {graph_version: $version}) "
            "RETURN a.node_id AS atom_id, t.title AS topic ORDER BY t.toc_order, a.toc_order",
            version=graph["version"],
        )
        memberships = [dict(record) for record in records]
        topic_records = session.run(
            "MATCH (t:Topic {graph_version: $version}) RETURN t.title AS title "
            "ORDER BY t.toc_order, t.title", version=graph["version"],
        )
        topics = [dict(record) for record in topic_records]
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        public = _public(state, graph)
        mastery = {}
        try:
            path_record = json.loads((_path(document_id, chat_id).parents[2] / 'user_path.json').read_text(encoding='utf-8'))
            if path_record.get('chat_id') == chat_id:
                profile = (path_record.get('documents') or {}).get(document_id) or {}
                mastery = {item['node_id']: item for item in profile.get('topics', [])
                           if isinstance(item, dict) and isinstance(item.get('node_id'), str)
                           and item.get('status') in ('mastered', 'developing', 'needs_review', 'unassessed')}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        planned = {item["node_id"]: item for item in public["atoms"]}
        chapters = {chapter['title']: chapter for chapter in public['chapters']}
        excluded = {item["node_id"]: item for item in public["excluded_atoms"]}
        selected_ids = set(planned)
        active_edges = _candidate_edges(graph) if (_is_linear(graph) or _onboarding_complete(state)) else []
        active_pairs = {(edge.get("prerequisite_id"), edge.get("dependent_id"))
                        for edge in active_edges if edge.get("prerequisite_id") in selected_ids
                        and edge.get("dependent_id") in selected_ids}
        nodes = []
        for topic in topics:
            title = topic.get("title")
            if isinstance(title, str):
                nodes.append({"id": f"topic:{title}", "type": "topic", "title": title})
        for atom in graph["topics"]:
            node_id = atom.get("node_id")
            if not node_id:
                continue
            item = planned.get(node_id)
            saved = state["atoms"].get(node_id, {})
            chapter = chapters.get(item['chapter'], {}) if item else {}
            placement = chapter.get('node_placement') or {}
            blocked_id = placement.get('blocked_id')
            blocked = bool(blocked_id and blocked_id != node_id
                           and state['atoms'].get(blocked_id, {}).get('status') != 'complete')
            placement_test = bool(chapter.get('placement') or (placement.get('active') and placement.get('test')))
            available = bool(item and not item['locked'] and not blocked and not placement_test
                             and (_is_linear(graph) or _onboarding_complete(state)))
            nodes.append({"id": node_id, "type": "atom", "title": atom.get("title") or node_id,
                          "objective": atom.get("learning_objective") or "", "topic": atom.get("topic") or "",
                          "chapter": item.get("chapter") if item else None,
                          "status": saved.get("status"), "score": saved.get("score"),
                          "mastery": (mastery.get(node_id) or {}).get("status"),
                          "source_refs": atom.get("chunk_ids") or [],
                          "related_resources": atom.get("related_resources") if isinstance(atom.get("related_resources"), list) else [],
                          "available": available, "placement_blocked": blocked or placement_test,
                          "in_plan": bool(item), "excluded_reason": (excluded.get(node_id) or {}).get("reason")})
        ids = {node["id"] for node in nodes}
        edges = [{"source": row["atom_id"], "target": f"topic:{row['topic']}", "type": "IN_TOPIC"}
                 for row in memberships if row.get("atom_id") in ids and f"topic:{row.get('topic')}" in ids]
        for key, edge_type in (("prerequisites", "PREREQUISITE_OF"),
                               ("candidate_prerequisites", "CANDIDATE_PREREQUISITE_OF")):
            for edge in graph.get(key) or []:
                source, target = edge.get("prerequisite_id"), edge.get("dependent_id")
                if source in ids and target in ids:
                    edges.append({"source": source, "target": target, "type": edge_type,
                                  "active": (source, target) in active_pairs,
                                  "rationale": edge.get("rationale") or ""})
        for resource in state.get("graph_resources", []):
            if resource.get("atom_id") not in ids or resource.get("graph_version") != graph["version"]:
                continue
            resource_id = "resource:" + resource["id"]
            nodes.append({"id": resource_id, "type": "resource", "title": resource["title"],
                          "url": resource["url"], "kind": resource["kind"], "detail": resource.get("detail", "")})
            edges.append({"source": resource_id, "target": resource["atom_id"], "type": "RESOURCE_FOR"})
        return {"document_id": document_id, "version": graph["version"], "course": graph.get("course"),
                "nodes": nodes, "edges": edges, "progress": public["progress"],
                "onboarding": public["onboarding"]["status"]}


def add_graph_resource(document_id: str, chat_id: str, atom_id: str, resource: dict) -> dict:
    graph = _load_graph(document_id)
    if atom_id not in {atom.get("node_id") for atom in graph.get("topics", [])}:
        raise ValueError("Choose an atom from this course.")
    if not isinstance(resource, dict):
        raise ValueError("Choose a valid resource.")
    url = resource.get("url")
    title = resource.get("title")
    kind = resource.get("kind")
    if not isinstance(url, str) or len(url) > 2048 or not isinstance(title, str) or not title.strip() or len(title) > 300 or kind not in ("book", "article"):
        raise ValueError("Choose a valid resource.")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ("openlibrary.org", "en.wikipedia.org") or parsed.username or parsed.password:
        raise ValueError("Choose a valid resource.")
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        resources = state.setdefault("graph_resources", [])
        existing = next((item for item in resources if item.get("url") == url and item.get("atom_id") == atom_id and item.get("graph_version") == graph["version"]), None)
        if existing:
            return {"resource": existing, "added": False}
        item = {"id": secrets.token_urlsafe(12), "graph_version": graph["version"], "atom_id": atom_id,
                "title": title.strip(), "url": url, "kind": kind,
                "detail": str(resource.get("detail") or "")[:400]}
        resources.append(item)
        _save(document_id, chat_id, state)
        return {"resource": item, "added": True}


def mark_quiz(document_id: str, chat_id: str, final: bool) -> None:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if final:
            state["final_complete"] = True
        else:
            state["opening_complete"] = True
        _save(document_id, chat_id, state)


def skip_opening(document_id: str, chat_id: str) -> dict:
    """Mark the learner's choice to skip the opening quiz and start teaching."""
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        state["opening_complete"] = True
        _save(document_id, chat_id, state)
        return _public(state, graph)


def set_learning_scope(document_id: str, chat_id: str, include_through_node_id: str,
                       reason: str = "") -> dict:
    """Exclude atoms after a learner-selected boundary, preserving book order."""
    graph = _load_graph(document_id)
    topics = graph.get("topics") or []
    node_ids = [topic["node_id"] for topic in topics]
    if include_through_node_id not in node_ids:
        raise ValueError("The requested learning boundary is not in this course graph.")
    boundary = node_ids.index(include_through_node_id)
    excluded_topics = topics[boundary + 1:]
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        state["learning_scope"] = {
            "include_through_node_id": include_through_node_id,
            "excluded_atom_ids": [topic["node_id"] for topic in excluded_topics],
            "reason": str(reason or "Outside the learner's requested scope.")[:300],
        }
        _save(document_id, chat_id, state)
        result = _public(state, graph)
        result["scope_update"] = {
            "included_count": boundary + 1,
            "excluded_atoms": result["excluded_atoms"],
        }
        return result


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


def _has_embedded_sources(topic: dict) -> bool:
    """True when the atom was published with a self-contained source snapshot.

    Legacy atoms (published before source snapshots existed) have neither
    ``source_passages`` nor ``source_coverage`` and use the compatibility path.
    """
    if topic.get("source_passages"):
        return True
    return topic.get("source_coverage") in (
        "verified", "semantically_verified", "unverified", "insufficient"
    )


def _embedded_source_chunks(topic: dict) -> list[dict]:
    """Valid document passages embedded in the atom, in stored order."""
    passages = topic.get("source_passages")
    if not isinstance(passages, list):
        return []
    result: list[dict] = []
    seen_ids: set[str] = set()
    seen_content: set[tuple[str, str]] = set()
    for passage in passages:
        if not isinstance(passage, dict):
            continue
        if passage.get("provenance") != "document":
            continue
        page = teacher.normalize_page(passage.get("page_number"))
        if not page:
            continue
        text = str(passage.get("text") or "")
        if not text.strip():
            continue
        chunk_id = str(passage.get("chunk_id") or "")
        content_key = (page, text)
        if (chunk_id and chunk_id in seen_ids) or content_key in seen_content:
            continue
        if chunk_id:
            seen_ids.add(chunk_id)
        seen_content.add(content_key)
        result.append({
            "chunk_id": chunk_id,
            "page": page,
            "text": text,
            "provenance": "document",
            "extraction_metadata": passage.get("extraction_metadata"),
        })
    return result


def _source(document_id: str, topic: dict) -> str:
    if _has_embedded_sources(topic):
        # Authoritative snapshot: never silently fall back to the chunk store.
        chunks = _embedded_source_chunks(topic)
        if not chunks:
            _LOGGER.warning(
                "Atom %s has embedded source metadata but no valid document passages.",
                topic.get("node_id"),
            )
        else:
            degraded = [
                chunk["chunk_id"] for chunk in chunks
                if (chunk.get("extraction_metadata") or {}).get("quality_status") in ("degraded", "failed")
            ]
            if degraded:
                _LOGGER.warning(
                    "Atom %s uses %d passage(s) with degraded extraction quality: %s",
                    topic.get("node_id"), len(degraded), degraded,
                )
        return "\n\n".join(f"[Page {chunk['page']}] {chunk['text']}" for chunk in chunks)[:22000]
    return _legacy_source(document_id, topic)


def _legacy_source(document_id: str, topic: dict) -> str:
    """Compatibility path for atoms published before embedded source snapshots."""
    refs = _chunk_refs(topic)

    def eligible(chunks: list[dict]) -> list[dict]:
        result = []
        seen_ids: set[str] = set()
        seen_content: set[tuple[str, str]] = set()
        for chunk in chunks:
            page = teacher.normalize_page(chunk.get("page"))
            if chunk.get("provenance") != "document" or not page:
                continue
            chunk_id = str(chunk.get("chunk_id") or "")
            content_key = (page, str(chunk.get("text") or ""))
            if (chunk_id and chunk_id in seen_ids) or content_key in seen_content:
                continue
            if chunk_id:
                seen_ids.add(chunk_id)
            seen_content.add(content_key)
            result.append({**chunk, "page": page})
        return result

    try:
        chunks = eligible(_fetch_chunks(document_id, refs[:8])) if refs else []
    except Exception:
        _LOGGER.warning("Could not retrieve referenced chunks for atom %s", topic.get("node_id"), exc_info=True)
        chunks = []
    if not chunks:
        if refs:
            _LOGGER.info("No eligible document chunks found for referenced IDs on atom %s; trying search.",
                         topic.get("node_id"))
        else:
            _LOGGER.info("No referenced chunk IDs for atom %s; trying search.", topic.get("node_id"))
        try:
            chunks = eligible(_search_chunks(document_id, topic["title"], 5))
        except Exception:
            _LOGGER.warning("Could not search for source material for atom %s", topic.get("node_id"), exc_info=True)
            chunks = []
        if not chunks:
            _LOGGER.info("No eligible document chunks found by search for atom %s.", topic.get("node_id"))
    return "\n\n".join(f"[Page {chunk['page']}] {chunk['text']}" for chunk in chunks)[:22000]


def _chapter_source(document_id: str, chapter: dict) -> str:
    """All passages for a chapter, plus likely end-of-chapter question sections."""
    parts: list[str] = []
    seen: set[str] = set()
    for topic in chapter["atoms"]:
        if _has_embedded_sources(topic):
            for chunk in _embedded_source_chunks(topic):
                chunk_id = chunk.get("chunk_id")
                if chunk_id and chunk_id not in seen:
                    seen.add(chunk_id)
                    parts.append(f"[Page {chunk['page']}] {chunk['text']}")
            continue
        refs = _chunk_refs(topic)
        if not refs:
            continue
        try:
            chunks = _fetch_chunks(document_id, refs[:8])
        except Exception:
            chunks = []
        for chunk in chunks:
            chunk_id = chunk.get("chunk_id")
            if chunk_id and chunk_id not in seen and chunk.get("provenance") == "document" and chunk.get("page"):
                seen.add(chunk_id)
                parts.append(f"[Page {chunk.get('page') or '?'}] {chunk['text']}")
    try:
        terms = "تمرین پرسش سوال" if document_language() == "fa" else "exercises review questions"
        extra = _search_chunks(document_id, f"{chapter['title']} {terms}", 8)
    except Exception:
        extra = []
    for chunk in extra:
        chunk_id = chunk.get("chunk_id")
        if chunk_id and chunk_id not in seen and chunk.get("provenance") == "document" and chunk.get("page"):
            seen.add(chunk_id)
            parts.append(f"[Page {chunk.get('page') or '?'}] {chunk['text']}")
    return "\n\n".join(parts)[:30000]


def _atom_questions(document_id: str, topic: dict, chapter: dict | None, linear: bool) -> list[dict]:
    source = _source(document_id, topic)
    book_text = _chapter_source(document_id, chapter) if linear and chapter else source
    word_count = len(re.findall(r"\b[\w'-]+\b", source))
    content_count = (word_count + 99) // 100
    try:
        time_count = (max(0, int(topic.get("estimated_time_min") or 0)) + 4) // 5
    except (TypeError, ValueError):
        time_count = 0
    try:
        difficulty_count = (max(0, int(topic.get("difficulty_weight") or 0)) * 3 + 3) // 4
    except (TypeError, ValueError):
        difficulty_count = 0
    question_count = max(MIN_ATOM_TEST_SIZE, content_count, time_count, difficulty_count)
    questions = book_questions.build_questions(
        source, book_text, _complete, question_count, topic["title"])
    if len(questions) < question_count:
        retry = book_questions.build_questions(
            source, book_text, _complete, question_count - len(questions), topic["title"])
        seen = {str(question.get("question") or "").strip().casefold() for question in questions}
        for question in retry:
            key = str(question.get("question") or "").strip().casefold()
            if key and key not in seen:
                questions.append(question)
                seen.add(key)
    if len(questions) < MIN_ATOM_TEST_SIZE:
        raise ValueError("The assessment agent could not prepare enough valid questions. Please retry.")
    return [{**question, "topic": topic.get("title", ""), "node_id": topic.get("node_id", "")} for question in questions]


def _json_response(raw: str) -> dict:
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The Socratic agent returned an invalid response.")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("The Socratic agent returned an invalid response.")
    return value


def _socratic_questions(document_id: str, topic: dict) -> list[dict]:
    source = _source(document_id, topic)
    if not source.strip():
        raise ValueError("No source passages were found for this atom.")
    raw = _complete(
        "Choose a suitable number of Socratic assessment questions for a learner who has just studied the supplied lesson topic. "
        "Base the number on how many distinct important ideas the source contains; do not use a fixed count. "
        "Ask enough questions to cover the topic without repeating the same idea. Each question should invite "
        "explanation, reasoning, or application, not recall alone. Return JSON only: "
        '{"questions":[{"question":"...","rubric":"...","reference_answer":"..."}]}. '
        "Use only the supplied source. Keep reference answers and rubrics private; they are for scoring.",
        json.dumps({"topic": topic.get("title"), "objective": topic.get("learning_objective"),
                    "source_passages": source[:18000]}, ensure_ascii=False),
        min(7000, max(2200, len(re.findall(r"\b[\w'-]+\b", source)) * 8 + 1200)))
    value = _json_response(raw)
    questions = value.get("questions")
    if not isinstance(questions, list):
        raise ValueError("The Socratic agent could not prepare the questions. Please retry.")
    valid = [{"question": str(q.get("question", "")).strip(),
              "rubric": str(q.get("rubric", "")).strip(),
              "reference_answer": str(q.get("reference_answer", "")).strip()}
             for q in questions if isinstance(q, dict)]
    valid = [q for q in valid if q["question"] and q["rubric"] and q["reference_answer"]]
    if not valid:
        raise ValueError("The Socratic agent could not prepare any valid questions. Please retry.")
    return valid


def _socratic_probe(topic: str, question: str, rubric: str, answer: str, source: str) -> tuple[str, str]:
    raw = _complete(
        "You are a Socratic tutor. Briefly acknowledge one useful part of the learner's reasoning without giving away the answer, "
        "then ask one concise probing follow-up that helps them examine their reasoning. Return JSON only: "
        '{"feedback":"...","probe":"..."}. Use only the source and rubric.',
        json.dumps({"topic": topic, "question": question, "rubric": rubric,
                    "learner_answer": answer, "source_passages": source[:10000]}, ensure_ascii=False), 600)
    try:
        result = _json_response(raw)
        feedback, probe = str(result.get("feedback", "")).strip(), str(result.get("probe", "")).strip()
    except (ValueError, json.JSONDecodeError):
        feedback, probe = "", ""
    default_feedback = "ممنون که توضیح دادید چگونه فکر می‌کنید." if teaching_language() == "fa" else "Thanks for explaining your thinking."
    default_probe = "چه شواهد یا استدلالی از پاسخ شما پشتیبانی می‌کند؟" if teaching_language() == "fa" else "What evidence or reasoning supports your answer?"
    return feedback or default_feedback, probe or default_probe


def _socratic_score(topic: str, question: dict, answer: str, probe_answer: str, source: str) -> tuple[int, str]:
    raw = _complete(
        "Score the learner's understanding from 0 to 100 using the rubric. Consider both their initial answer and follow-up reasoning. "
        "Be fair about equivalent wording. Return JSON only: {\"score\":0,\"feedback\":\"brief actionable feedback\"}. "
        "Use only the supplied source.",
        json.dumps({"topic": topic, "question": question["question"], "rubric": question["rubric"],
                    "reference_answer": question["reference_answer"], "initial_answer": answer,
                    "follow_up_answer": probe_answer, "source_passages": source[:10000]}, ensure_ascii=False), 500)
    try:
        result = _json_response(raw)
        score = max(0, min(100, int(float(result.get("score", 0)))))
        feedback = str(result.get("feedback", "")).strip()
    except (ValueError, TypeError, json.JSONDecodeError):
        score, feedback = 0, ("امکان ارزیابی پاسخ وجود نداشت. لطفاً دوباره در آزمون شرکت کنید." if teaching_language() == "fa" else "The answer could not be scored. Please retake this assessment.")
    return score, feedback


def _chapter_questions(document_id: str, chapter: dict) -> list[dict]:
    source = _chapter_source(document_id, chapter)
    if not source.strip():
        raise ValueError("No source passages were found for this chapter.")
    word_count = len(re.findall(r"\b[\w'-]+\b", source))
    question_capacity = max(6, (word_count + 179) // 180)
    questions = book_questions.build_questions(
        source, source, _complete, question_capacity, chapter["title"])
    if len(questions) < 3:
        raise ValueError("The assessment agent could not prepare the chapter quiz. Please retry.")
    return questions


def _pages_from_source(source: str) -> list[str]:
    return teacher.pages_from_source(source)


def _prerequisite_context(graph: dict, state: dict, unit: dict) -> list[dict]:
    unit_atoms = set(unit.get("atom_ids") or [])
    topics = {topic["node_id"]: topic for topic in graph.get("topics", [])}
    titles = {str(topic.get("title") or "").strip(): topic["node_id"] for topic in graph.get("topics", [])}
    context: list[dict] = []
    seen: set[str] = set()
    for edge in _candidate_edges(graph):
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
    for node_id in unit.get("atom_ids") or []:
        topic = _topic(graph, node_id)
        passages: list[str] = []
        seen: set[str] = set()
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
               chapter_title: str | None = None, force: bool = False, interactive_only: bool = False) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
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
        if _unit_locked(state, plan, unit_id):
            raise ValueError("Complete the previous teaching unit before starting this unit.")
        chapter_ids = set(_chapter_atom_ids(chapter))
        known_topics = {topic["node_id"] for topic in graph.get("topics", [])}
        for node_id in unit.get("atom_ids") or []:
            if node_id not in chapter_ids or node_id not in known_topics:
                raise ValueError("This teaching unit references an atom that is no longer available.")
        unit_state = state.setdefault("teaching_units", {}).setdefault(unit_id, _new_unit())
        if (force or interactive_only) and unit_state.get("interactive"):
            raise ValueError("A lesson cannot be regenerated while an interactive session exists.")
        if unit_state.get("interactive"):
            return _public(state, graph)
        cached_lesson = unit_state.get("lesson") or {}
        if (not cached_lesson.get("provenance") and cached_lesson.get("format") == "plain"
                and (cached_lesson.get("warnings") or not cached_lesson.get("markdown"))):
            old_sections = cached_lesson.get("sections") or []
            old_content = old_sections[0].get("content", "") if old_sections and isinstance(old_sections[0], dict) else ""
            recoverable = cached_lesson.get("markdown") or old_content
            if recoverable:
                cached_lesson = teacher.markdown_lesson(recoverable, unit)
                unit_state["lesson"] = cached_lesson
        needs_structure_retry = (
            cached_lesson.get("format") == "plain"
            and not unit_state.get("structure_retry_attempted")
        )
        if cached_lesson and not force and not interactive_only and not needs_structure_retry:
            _save(document_id, chat_id, state)
            return _public(state, graph)

        atom_sources = _unit_sources(document_id, graph, unit)
        if not any(item["source"].strip() for item in atom_sources):
            message = ("منبع آموزشی قابل تأیید برای این بخش در دسترس نیست." if teaching_language() == "fa" else
                       "No verified instructional source is available for this unit.")
            lesson = teacher.markdown_lesson(message, unit)
            lesson["provenance"] = "insufficient_source"
            lesson["warnings"].append(message)
            lesson["diagnostics"] = [{"code": "source_unavailable", "message": message}]
            lesson["teaching_language"] = teaching_language() or "en"
            lesson["generated_at"] = _now()
            if interactive_only:
                unit_state["interactive_lesson"] = lesson
            else:
                unit_state.update({"lesson": lesson, "structure_retry_attempted": True,
                                   "attempts": unit_state.get("attempts", 0) + 1})
                _recompute_unit_status(state, unit)
            _save(document_id, chat_id, state)
            return _public(state, graph)
        prerequisites = _prerequisite_context(graph, state, unit)
        unit["blueprint"] = interactive.blueprint(unit, atom_sources, prerequisites, teaching_language() or "en")
        grounded_sources = [item for item in atom_sources if item["source"].strip()]
        generation_unit = dict(unit)
        generation_unit["atom_ids"] = [item["node_id"] for item in grounded_sources]
        generation_unit["learning_objectives"] = [item["objective"] for item in grounded_sources]
        generation_unit["blueprint"] = interactive.blueprint(generation_unit, grounded_sources, prerequisites, teaching_language() or "en")
        validation_unit = {**unit, "atom_titles": {item["node_id"]: item["title"] for item in atom_sources}}
        system, user, limit = teacher.build_unit_prompt(
            graph.get("course"), chapter["title"], generation_unit, grounded_sources,
            prerequisites, _learner_evidence(state, chapter))
        raw = _complete_lesson(system, user, limit)
        try:
            lesson, warnings = teacher.parse_lesson(raw, validation_unit, allow_partial=True)
        except Exception as first_error:
            repaired = ""
            try:
                repaired = _repair_lesson(user, raw, unit, str(first_error), limit)
                lesson, warnings = teacher.parse_lesson(repaired, validation_unit, allow_partial=True)
            except Exception as repair_error:
                _LOGGER.warning(
                    "Could not validate structured lesson for unit %s (%s); repair failed (%s). "
                    "Recovering the available response as Markdown.",
                    unit_id, first_error, repair_error)
                try:
                    lesson = teacher.markdown_lesson(raw, unit)
                except teacher.LessonError:
                    lesson = teacher.markdown_lesson(repaired, unit)
                lesson["raw_draft"] = raw
                warnings = lesson["warnings"]
        lesson["warnings"] = warnings
        if lesson.get("format") != "structured":
            lesson["diagnostics"] = [{
                "code": "lesson_parse_failed",
                "message": "The lesson could not be parsed into a structured lesson. Rework this unit.",
            }]
        if lesson.get("format") == "structured":
            sent_passages = json.loads(user).get("source_passages") or ""
            sent_sources = []
            for index, item in enumerate(grounded_sources):
                label = f"### Atom {item['node_id']}: {item['title']}"
                start = sent_passages.find(label)
                next_label = (f"### Atom {grounded_sources[index + 1]['node_id']}: {grounded_sources[index + 1]['title']}"
                              if index + 1 < len(grounded_sources) else None)
                end = sent_passages.find(next_label, start + len(label)) if start >= 0 and next_label else -1
                block = sent_passages[start:end if end >= 0 else None] if start >= 0 else ""
                sent_text = block.partition("\n")[2].strip()
                sent_sources.append({**item, "source": sent_text, "pages": _pages_from_source(sent_text)})
            teacher.validate_grounded_coverage(lesson, unit, sent_sources, _complete)
        else:
            lesson["provenance"] = "unverified"
        lesson["generated_at"] = _now()
        lesson["teaching_language"] = teaching_language() or "en"

        if interactive_only:
            unit_state["interactive_lesson"] = lesson
            _save(document_id, chat_id, state)
            return _public(state, graph)

        unit_state.update({"lesson": lesson,
                           "attempts": unit_state.get("attempts", 0) + 1,
                           "structure_retry_attempted": lesson.get("format") != "structured",
                           "started_at": unit_state.get("started_at") or _now()})
        for node_id in unit["atom_ids"]:
            item = state["atoms"][node_id]
            item["unit_id"] = unit_id
            if node_id in lesson.get("covered_atom_ids", []) and item.get("status") in (None, "not_started"):
                item["status"] = "taught"
                item.setdefault("started_at", _now())
        _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return _public(state, graph)


class InteractiveConflict(ValueError):
    code = "interactive_conflict"


_MAX_INTERACTIVE_RECEIPTS = 1024


def _interactive_result(state, graph, receipt):
    result = _public(state, graph)
    result["interactive_receipt"] = receipt
    return result


def _check_interactive_request(session, action, answer, session_id, question_id, revision, submission_id):
    if not isinstance(submission_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", submission_id):
        raise ValueError("A valid submission_id is required.")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise ValueError("A valid session revision is required.")
    fingerprint = hashlib.sha256(json.dumps([action, session_id, question_id, revision, answer],
                                             ensure_ascii=False).encode()).hexdigest()
    previous = next((item for item in session.get("processed_submissions", []) if item["id"] == submission_id), None)
    if previous:
        if previous["fingerprint"] != fingerprint:
            raise InteractiveConflict("Submission ID was already used for a different request.")
        return previous
    if session_id != session["session_id"] or revision != session["revision"]:
        raise InteractiveConflict("The interactive session has changed; reload before continuing.")
    if question_id != (session.get("question") or {}).get("id"):
        raise InteractiveConflict("This request targets an outdated question; reload before continuing.")
    if len(session.get("processed_submissions", [])) >= _MAX_INTERACTIVE_RECEIPTS:
        raise InteractiveConflict("This session has reached its submission history limit.")
    return fingerprint


def interactive_action(document_id: str, chat_id: str, unit_id: str, action: str,
                       language: str | None = None, answer: str = "", *,
                       session_id: str | None = None, question_id: str | None = None,
                       revision: int | None = None, submission_id: str | None = None) -> dict:
    validate_teaching_language(language)
    with teaching_language_context(language):
        if action == "start":
            path = _path(document_id, chat_id)
            with course_lock(path):
                transaction = {"path": path, "state": None, "dirty": False}
                token = _transaction.set(transaction)
                try:
                    result = _interactive_action(document_id, chat_id, unit_id, action, language, answer,
                                                 session_id, question_id, revision, submission_id)
                    if transaction["dirty"]:
                        _write_state(path, transaction["state"])
                    return result
                finally:
                    _transaction.reset(token)
        analysis = None
        next_question = None
        if action in ("answer", "clarify"):
            answer = str(answer or "").strip()
            if not answer or len(answer) > 4000:
                raise ValueError("Enter a response of at most 4000 characters.")
            graph = _load_graph(document_id)
            with course_lock(_path(document_id, chat_id)):
                state = _state(document_id, chat_id, graph)
                unit_state = state.get("teaching_units", {}).get(unit_id) or {}
                session = unit_state.get("interactive")
                if not session:
                    raise ValueError("Start the interactive lesson first.")
                if language is not None and language != session["language"]:
                    raise ValueError("The interactive session language cannot be changed; resume in its original language.")
                checked = _check_interactive_request(session, action, answer, session_id, question_id, revision, submission_id)
                if isinstance(checked, dict):
                    return _interactive_result(state, graph, checked.get("result"))
                if session["status"] != "waiting_for_answer":
                    raise ValueError("This lesson is not waiting for an answer.")
                unit = next((planner.unit_by_id(plan, unit_id) for plan in state["teaching_plans"].values()
                             if planner.unit_by_id(plan, unit_id)), None)
                if not unit:
                    raise ValueError("Unknown teaching unit.")
                snapshot = copy.deepcopy(session)
            source = "\n\n".join(item["source"] for item in _unit_sources(document_id, graph, unit))[:16000]
            if not source.strip():
                raise ValueError("No source passages were found for this unit.")
            with teaching_language_context(snapshot["language"]):
                analysis = interactive.analyze(snapshot, answer, source, _complete, action == "clarify")
        elif action == "continue":
            graph = _load_graph(document_id)
            with course_lock(_path(document_id, chat_id)):
                state = _state(document_id, chat_id, graph)
                unit_state = state.get("teaching_units", {}).get(unit_id) or {}
                session = unit_state.get("interactive")
                if not session:
                    raise ValueError("Start the interactive lesson first.")
                if language is not None and language != session["language"]:
                    raise ValueError("The interactive session language cannot be changed; resume in its original language.")
                checked = _check_interactive_request(session, action, answer, session_id, question_id, revision, submission_id)
                if isinstance(checked, dict):
                    return _interactive_result(state, graph, checked.get("result"))
                if session["status"] != "ready_to_continue":
                    raise ValueError("Invalid interactive teaching transition.")
                lesson = unit_state.get(session.get("lesson_key", "lesson")) or {}
                if session.get("lesson_version") != _lesson_version(lesson):
                    raise InteractiveConflict("The lesson changed during this session; reload and contact support.")
                index = session["section_index"] + 1
                section = copy.deepcopy(lesson["sections"][index]) if index < len(lesson["sections"]) else None
                unit = next((planner.unit_by_id(plan, unit_id) for plan in state["teaching_plans"].values()
                             if planner.unit_by_id(plan, unit_id)), None)
                if not unit:
                    raise ValueError("Unknown teaching unit.")
                selected_language = session["language"]
            if section is not None:
                source = "\n\n".join(item["source"] for item in _unit_sources(document_id, graph, unit))[:16000]
                if not source.strip():
                    raise ValueError("No source passages were found for this unit.")
                with teaching_language_context(selected_language):
                    next_question = interactive.question(section, source, selected_language, _complete)
        return _interactive_action(document_id, chat_id, unit_id, action, language, answer,
                                   session_id, question_id, revision, submission_id, analysis, next_question)


def _interactive_action(document_id: str, chat_id: str, unit_id: str, action: str,
                        language: str | None, answer: str, session_id: str | None,
                        question_id: str | None, revision: int | None, submission_id: str | None,
                        analysis: dict | None = None, next_question: dict | None = None) -> dict:
    if action == "start":
        original_language = document_language() or "en"
        original_graph = _load_graph(document_id)
        with course_lock(_path(document_id, chat_id)):
            original_state = _state(document_id, chat_id, original_graph)
            existing = original_state.get("teaching_units", {}).get(unit_id, {})
            existing_session = existing.get("interactive")
            if existing_session:
                if language is not None and language != existing_session.get("language"):
                    raise ValueError("The interactive session language cannot be changed; resume in its original language.")
                return _public(original_state, original_graph)
            language = language or "en"
            old_lesson = existing.get("lesson") or {}
            regenerate = bool(old_lesson and old_lesson.get("teaching_language", original_language) != language)
            retry_unverified = bool(old_lesson and not old_lesson.get("validated"))
        with teaching_language_context(language):
            teach_unit(document_id, chat_id, unit_id, force=retry_unverified and not regenerate,
                       interactive_only=regenerate)
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        unit = next((planner.unit_by_id(plan, unit_id) for plan in state["teaching_plans"].values()
                     if planner.unit_by_id(plan, unit_id)), None)
        if not unit:
            raise ValueError("Unknown teaching unit.")
        chapter = _chapter_for(state, graph, unit["atom_ids"][0])
        if not chapter or not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("This teaching unit is locked.")
        unit_state = state["teaching_units"][unit_id]
        session = unit_state.get("interactive")
        if session and language is not None and language != session.get("language"):
            raise ValueError("The interactive session language cannot be changed; resume in its original language.")
        lesson_key = session.get("lesson_key", "lesson") if session else ("interactive_lesson" if action == "start" and regenerate else "lesson")
        lesson = unit_state.get(lesson_key) or {}
        if action == "start" and not session and (not lesson.get("validated") or not lesson.get("sections")):
            return _public(state, graph)
        if not lesson.get("validated") or not lesson.get("sections"):
            raise ValueError("A validated structured lesson is required; rework this unit first.")
        if session and session.get("lesson_version") != _lesson_version(lesson):
            raise InteractiveConflict("The lesson changed during this session; reload and contact support.")
        if session and lesson.get("teaching_language") and lesson["teaching_language"] != session["language"]:
            raise InteractiveConflict("The lesson language does not match the interactive session.")
        sources = _unit_sources(document_id, graph, unit)
        source = "\n\n".join(item["source"] for item in sources)[:16000]
        if not source.strip():
            raise ValueError("No source passages were found for this unit.")
        if action == "start" and not session:
            session = {"status": "ready_to_continue", "language": language,
                       "session_id": secrets.token_urlsafe(18), "revision": 0, "processed_submissions": [],
                       "lesson_version": _lesson_version(lesson),
                       "lesson_key": lesson_key,
                       "blueprint": interactive.blueprint(unit, sources, _prerequisite_context(graph, state, unit), language),
                       "section_index": -1, "section_count": len(lesson["sections"]),
                       "history": [], "diagnoses": {}}
            unit_state["interactive"] = session
        elif not session:
            raise ValueError("Start the interactive lesson first.")
        fingerprint = None
        if action != "start":
            fingerprint = _check_interactive_request(session, action, answer, session_id, question_id, revision, submission_id)
            if isinstance(fingerprint, dict):
                return _interactive_result(state, graph, fingerprint.get("result"))
        if action in ("start", "continue") and session["status"] == "ready_to_continue":
            index = session["section_index"] + 1
            if index >= len(lesson["sections"]):
                session["status"] = "completed"
                session["question"] = None
                _complete_interactive_unit(state, unit)
            else:
                section = lesson["sections"][index]
                if action == "start":
                    with teaching_language_context(session["language"]):
                        question = interactive.question(section, source, session["language"], _complete)
                else:
                    question = next_question
                if not question or not section.get("atom_ids"):
                    raise ValueError("The lesson section cannot be used for an interactive question.")
                question["id"] = secrets.token_urlsafe(18)
                question["atom_id"] = section["atom_ids"][0]
                session.update({"section_index": index, "section": section, "question": question,
                                "status": "waiting_for_answer", "feedback": "", "hint": ""})
        elif action in ("answer", "clarify"):
            answer = str(answer or "").strip()
            if not answer or len(answer) > 4000:
                raise ValueError("Enter a response of at most 4000 characters.")
            if session["status"] != "waiting_for_answer":
                raise ValueError("This lesson is not waiting for an answer.")
            interactive.record(session, answer, analysis, action == "clarify")
        elif action != "start":
            raise ValueError("Invalid interactive teaching transition.")
        session["revision"] += 1
        if fingerprint:
            receipt = {"submission_id": submission_id, "session_id": session["session_id"],
                       "revision": session["revision"], "status": session["status"],
                       "question_id": (session.get("question") or {}).get("id"),
                       "section_index": session["section_index"], "feedback": session.get("feedback"),
                       "hint": session.get("hint")}
            session["processed_submissions"].append({"id": submission_id, "fingerprint": fingerprint, "result": receipt})
        _save(document_id, chat_id, state)
        return _interactive_result(state, graph, receipt) if fingerprint else _public(state, graph)


def teaching_plan(document_id: str, chat_id: str, chapter_title: str,
                  force: bool = False) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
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
        with course_lock(_path(document_id, chat_id)):
            state = _state(document_id, chat_id, graph)
            chapter = _chapter_for(state, graph, node_id)
            chapters_mode = _chapters_mode(state, graph)
            if not chapters_mode:
                raise ValueError("Finish onboarding before starting the course.")
            if chapter is None:
                raise ValueError("This atom is not part of your personalized plan.")
            if not _chapter_unlocked(state, graph, chapter["index"]):
                raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
            cstate = state["chapters"].get(chapter["title"], {})
            blocked_id = (cstate.get("node_placement") or {}).get("blocked_id")
            plan = _ensure_plan(document_id, state, graph, chapter) if blocked_id != node_id else None
            unit = planner.unit_for_atom(plan, node_id) if plan else None
            _save(document_id, chat_id, state)
        if unit:
            return teach_unit(document_id, chat_id, unit["unit_id"], chapter["title"])
    with course_lock(_path(document_id, chat_id)):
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
        validation_unit = {"unit_id": node_id, "title": topic["title"], "atom_ids": [node_id],
                           "atom_titles": {node_id: topic["title"]},
                           "learning_objectives": [topic.get("learning_objective") or ""]}
        try:
            checked, _ = teacher.parse_lesson(json.dumps({
                "sections": [{"title": topic["title"], "atom_ids": [node_id], "content": lesson}]
            }), validation_unit, allow_partial=True)
            teacher.validate_grounded_coverage(checked, validation_unit, [{
                "node_id": node_id, "title": topic["title"], "objective": topic.get("learning_objective"),
                "source": source, "pages": _pages_from_source(source),
            }], _complete)
            validated = checked["validated"]
            warnings = checked["warnings"]
            diagnostics = checked.get("diagnostics", [])
        except teacher.LessonError as error:
            validated, warnings = False, [str(error)]
            diagnostics = [{
                "code": "lesson_parse_failed",
                "message": "The lesson could not be parsed into a structured lesson. Rework this unit.",
            }]
        item.update({"lesson": lesson, "lesson_validation": {"validated": validated, "warnings": warnings,
                     "provenance": "source_grounded" if validated else "unverified",
                     "diagnostics": diagnostics}})
        if validated and item.get("status") in (None, "not_started"):
            item["status"] = "taught"
        _save(document_id, chat_id, state)
        return _public(state, graph)


def expand_atom(document_id: str, chat_id: str, node_id: str, reason: str = "review") -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with course_lock(_path(document_id, chat_id)):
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


def test(document_id: str, chat_id: str, node_id: str, replace: bool = False) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with course_lock(_path(document_id, chat_id)):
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
        if item.get("status") in (None, "not_started"):
            raise ValueError("Read this atom's explanation before taking its test.")
        if item.get("test"):
            if not replace:
                return _public(state, graph)
            if item["test"].get("mode") != "socratic":
                raise ValueError("Only an active Socratic session can be switched to the standard test.")
            item["test"] = None
        questions = _atom_questions(document_id, topic, chapter, _is_linear(graph))
        item["test"] = {"id": secrets.token_urlsafe(18), "questions": questions}
        item["status"] = "testing"
        _save(document_id, chat_id, state)
        return _public(state, graph)


def socratic_test(document_id: str, chat_id: str, node_id: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        chapter = _chapter_for(state, graph, node_id)
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        if chapter is None:
            raise ValueError("This atom is not part of your personalized plan.")
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter's quiz before starting this chapter.")
        item = state["atoms"][node_id]
        if not item.get("lesson") and not item.get("unit_id"):
            raise ValueError("Read this atom's explanation before starting its Socratic assessment.")
        if not _socratic_eligible(item):
            raise ValueError("Socratic assessment requires a standard test score of 40% or less.")
        if item.get("test"):
            if item["test"].get("mode") == "socratic":
                return _public(state, graph)
            raise ValueError("Finish or submit the active atom test before starting another assessment.")
        questions = _socratic_questions(document_id, topic)
        item["test"] = {"id": secrets.token_urlsafe(18), "mode": "socratic", "questions": questions,
                        "question_index": 0, "phase": "question", "dialogue": []}
        item["status"] = "testing"
        _save(document_id, chat_id, state)
        return _public(state, graph)


def socratic_reply(document_id: str, chat_id: str, node_id: str, test_id: str, answer: str) -> dict:
    graph = _load_graph(document_id)
    topic = _topic(graph, node_id)
    text = str(answer or "").strip()
    if not text or len(text) > 3000:
        raise ValueError("Write an answer of up to 3000 characters to continue.")
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _chapter_for(state, graph, node_id) is None:
            raise ValueError("This atom is outside your requested learning scope.")
        item = state["atoms"][node_id]
        test_data = item.get("test")
        if not test_data or test_data.get("id") != test_id or test_data.get("mode") != "socratic":
            raise ValueError("This Socratic assessment is no longer active.")
        if not _socratic_eligible(item):
            raise ValueError("Socratic assessment requires a standard test score of 40% or less.")
        index = int(test_data.get("question_index", 0))
        questions = test_data.get("questions") or []
        if index >= len(questions):
            raise ValueError("This Socratic assessment is no longer active.")
        question = questions[index]
        source = _source(document_id, topic)
        if test_data.get("phase") == "question":
            feedback, probe = _socratic_probe(topic.get("title", "this topic"), question["question"],
                                               question["rubric"], text, source)
            test_data.update({"phase": "probe", "current_answer": text, "feedback": feedback, "probe": probe})
            _save(document_id, chat_id, state)
            return _public(state, graph)

        initial_answer = test_data.get("current_answer", "")
        score, feedback = _socratic_score(topic.get("title", "this topic"), question,
                                          initial_answer, text, source)
        review = test_data.setdefault("dialogue", [])
        review.append({"question": question["question"], "answer": initial_answer,
                       "probe": test_data.get("probe", ""), "reflection": text,
                       "score": score, "feedback": feedback})
        if index + 1 < len(questions):
            test_data.update({"question_index": index + 1, "phase": "question"})
            for key in ("current_answer", "feedback", "probe"):
                test_data.pop(key, None)
            _save(document_id, chat_id, state)
            return _public(state, graph)

        final_score = round(sum(row["score"] for row in review) / len(review))
        attempt = {"mode": "socratic", "score": final_score, "review": review, "submitted_at": _now()}
        item.setdefault("test_history", []).append(attempt)
        item.update({"score": final_score, "attempts": item.get("attempts", 0) + 1,
                     "status": ("complete" if final_score >= PASS_SCORE else "needs_review") if not item.get("unit_id") else
                               ("complete" if item.get("completion_source") in ("unit_test", "placement") else "taught"), "test": None})
        update_user_path(chat_id, document_id, graph["topics"], "Socratic atom assessment submitted",
                         [{"node_id": node_id, "score": final_score,
                           "evidence": f"Socratic assessment: {final_score}% average across {len(review)} questions."}],
                         graph.get("course"))
        unit_id = item.get("unit_id")
        if unit_id:
            chapter = _chapter_for(state, graph, node_id)
            plan = (state.get("teaching_plans") or {}).get(chapter["title"]) if chapter else None
            unit = planner.unit_by_id(plan, unit_id) if plan else None
            if unit:
                _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": attempt}


def submit(document_id: str, chat_id: str, node_id: str, test_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    _topic(graph, node_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _chapter_for(state, graph, node_id) is None:
            raise ValueError("This atom is outside your requested learning scope.")
        item = state["atoms"][node_id]
        test_data = item.get("test")
        if not test_data or test_data["id"] != test_id or test_data.get("mode") == "socratic":
            raise ValueError("This atom test is no longer active.")
        questions = test_data["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(not str(a or "").strip() or len(str(a)) > 5000 for a in answers):
            raise ValueError("Answer every question before submitting the test.")
        review = [_review_answer(q, a) for q, a in zip(questions, answers)]
        score = round(sum(r["score"] for r in review) / len(review))
        attempt = {"score": score, "review": review, "submitted_at": _now()}
        history = item.setdefault("test_history", [])
        history.append(attempt)
        item.update({"score": score, "attempts": item.get("attempts", 0) + 1,
                     "status": ("complete" if score >= PASS_SCORE else "needs_review") if not item.get("unit_id") else
                               ("complete" if item.get("completion_source") in ("unit_test", "placement") else "taught"), "test": None})
        update_user_path(chat_id, document_id, graph["topics"], "Atom test submitted",
                         [{"node_id": node_id, "score": score, "evidence": f"Agent test: {score}% across {len(review)} questions."}], graph.get("course"))
        unit_id = item.get("unit_id")
        if unit_id:
            chapter = _chapter_for(state, graph, node_id)
            plan = (state.get("teaching_plans") or {}).get(chapter["title"]) if chapter else None
            unit = planner.unit_by_id(plan, unit_id) if plan else None
            if unit:
                _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": attempt}


def _assessment_unit(state, graph, unit_id):
    for chapter in _chapters_for(state, graph):
        plan = (state.get("teaching_plans") or {}).get(chapter["title"])
        unit = planner.unit_by_id(plan, unit_id) if plan else None
        if unit:
            if not _chapter_unlocked(state, graph, chapter["index"]) or _unit_locked(state, plan, unit_id):
                raise ValueError("Complete the previous unit before taking this test.")
            return chapter, unit, state["teaching_units"][unit_id]
    raise ValueError("This unit is not part of your course plan.")


def unit_test(document_id: str, chat_id: str, unit_id: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        chapter, unit, unit_state = _assessment_unit(state, graph, unit_id)
        if unit_state.get("interactive"):
            raise ValueError("Unit tests are unavailable for interactive lessons. Continue the interactive lesson instead.")
        if not unit_state.get("lesson"):
            raise ValueError("Study the unit before taking its test.")
        if not unit_state.get("assessment"):
            questions = []
            seen = set()
            for node_id in unit.get("atom_ids") or []:
                for question in _atom_questions(document_id, _topic(graph, node_id), chapter, False):
                    key = str(question.get("question") or "").strip().casefold()
                    if key and key not in seen:
                        seen.add(key)
                        questions.append(question)
            if not questions:
                raise ValueError("The assessment agent could not prepare the unit test. Please retry.")
            unit_state["assessment"] = {"id": secrets.token_urlsafe(18), "questions": questions}
        _save(document_id, chat_id, state)
        return _public(state, graph)


def unit_submit(document_id: str, chat_id: str, unit_id: str, test_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        chapter, unit, unit_state = _assessment_unit(state, graph, unit_id)
        if unit_state.get("interactive"):
            raise ValueError("Unit tests are unavailable for interactive lessons. Continue the interactive lesson instead.")
        assessment = unit_state.get("assessment") or {}
        if not assessment or assessment.get("id") != test_id:
            raise ValueError("This unit test is no longer active.")
        questions = assessment["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(not str(answer or "").strip() or len(str(answer)) > 5000 for answer in answers):
            raise ValueError("Answer every question before submitting the unit test.")
        review = [_review_answer(question, answer) for question, answer in zip(questions, answers)]
        average = sum(item["score"] for item in review) / len(review)
        passed = average >= UNIT_PASS_SCORE
        unit_state.update({"assessment": None, "assessment_score": round(average, 1),
                           "assessment_review": review, "assessment_passed": passed})
        if passed:
            for node_id in unit.get("atom_ids") or []:
                state["atoms"][node_id].update({"status": "complete", "completion_source": "unit_test", "test": None})
        _recompute_unit_status(state, unit)
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": {"score": round(average, 1), "passed": passed, "review": review}}


def chapter_quiz(document_id: str, chat_id: str, chapter_title: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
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


def placement_start(document_id: str, chat_id: str, chapter_title: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph) or not _onboarding_complete(state):
            raise ValueError("Complete knowledge-graph onboarding before taking a placement test.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter before taking this placement test.")
        if not _placement_permissions(state, chapter)[0]:
            raise ValueError("You did not identify this whole chapter as already known during onboarding.")
        cstate = state["chapters"][chapter["title"]]
        if cstate.get("quiz_complete"):
            raise ValueError("This chapter is already complete.")
        if not cstate.get("placement"):
            source = _chapter_source(document_id, chapter)
            if not source.strip():
                raise ValueError("No source passages were found for this chapter.")
            questions = book_questions.build_questions(source, source, _complete, 3, chapter["title"])
            if len(questions) < 3:
                raise ValueError("Could not prepare three placement questions. Please retry.")
            cstate["placement"] = {"id": secrets.token_urlsafe(18), "questions": questions[:3]}
        _save(document_id, chat_id, state)
        return _public(state, graph)


def placement_submit(document_id: str, chat_id: str, chapter_title: str,
                     test_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph) or not _onboarding_complete(state):
            raise ValueError("Complete knowledge-graph onboarding before taking a placement test.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter before taking this placement test.")
        if not _placement_permissions(state, chapter)[0]:
            raise ValueError("You did not identify this whole chapter as already known during onboarding.")
        cstate = state["chapters"][chapter["title"]]
        test = cstate.get("placement")
        if not test or test.get("id") != test_id or cstate.get("quiz_complete"):
            raise ValueError("This placement test is no longer active.")
        questions = test["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(not str(answer or "").strip() or len(str(answer)) > 5000 for answer in answers):
            raise ValueError("Answer every question before submitting the placement test.")
        review = [_review_answer(question, answer) for question, answer in zip(questions, answers)]
        score = round(sum(item["score"] for item in review) / len(review))
        passed = score >= PASS_SCORE
        cstate["placement"] = None
        cstate["placement_score"] = score
        if passed:
            cstate.update({"placement_passed": True, "quiz_complete": True, "score": score, "quiz": None})
            for topic in chapter["atoms"]:
                state["atoms"][topic["node_id"]].update({"status": "complete", "test": None,
                                                          "completion_source": "placement"})
            plan = state.get("teaching_plans", {}).get(chapter["title"]) or {}
            for unit in plan.get("units") or []:
                _recompute_unit_status(state, unit)
        elif _placement_permissions(state, chapter)[1]:
            cstate["node_placement"] = {"active": True}
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": {"score": score, "passed": passed,
                                                       "review": review, "mode": "placement"}}


def placement_nodes_start(document_id: str, chat_id: str, chapter_title: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph) or not _onboarding_complete(state):
            raise ValueError("Complete knowledge-graph onboarding before taking a placement test.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter before taking this placement test.")
        eligible_nodes = _placement_permissions(state, chapter)[1]
        if not eligible_nodes:
            raise ValueError("You did not identify any topics in this chapter as already known during onboarding.")
        cstate = state["chapters"][chapter["title"]]
        if cstate.get("quiz_complete"):
            raise ValueError("This chapter is already complete.")
        flow = cstate.setdefault("node_placement", {"active": True})
        flow["active"] = True
        blocked = flow.get("blocked_id")
        if blocked and state["atoms"].get(blocked, {}).get("status") != "complete":
            raise ValueError("Study and pass the test for the current topic before continuing.")
        flow.pop("blocked_id", None)
        if not flow.get("test"):
            topic = next((item for item in chapter["atoms"] if item["node_id"] in eligible_nodes
                          and state["atoms"][item["node_id"]].get("status") != "complete"), None)
            if topic is None:
                flow["active"] = False
                if _chapter_complete(state, chapter):
                    cstate["quiz_complete"] = True
                    cstate["placement_passed"] = True
            else:
                source = _source(document_id, topic)
                if not source.strip():
                    raise ValueError("No source passages were found for this topic.")
                questions = book_questions.build_questions(source, source, _complete, 1, topic["title"])
                if not questions:
                    raise ValueError("Could not prepare a question for this topic. Please retry.")
                flow.update({"node_id": topic["node_id"], "test": {
                    "id": secrets.token_urlsafe(18), "questions": questions[:1]}})
        _save(document_id, chat_id, state)
        return _public(state, graph)


def placement_nodes_submit(document_id: str, chat_id: str, chapter_title: str,
                           test_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph) or not _onboarding_complete(state):
            raise ValueError("Complete knowledge-graph onboarding before taking a placement test.")
        chapter = _find_chapter(state, graph, chapter_title)
        if not _chapter_unlocked(state, graph, chapter["index"]):
            raise ValueError("Finish the previous chapter before taking this placement test.")
        cstate = state["chapters"][chapter["title"]]
        flow = cstate.get("node_placement") or {}
        test = flow.get("test") or {}
        node_id = flow.get("node_id")
        if not flow.get("active") or not test or test.get("id") != test_id or node_id not in _placement_permissions(state, chapter)[1]:
            raise ValueError("This topic placement test is no longer active.")
        if not isinstance(answers, list) or len(answers) != 1 or not str(answers[0] or "").strip() or len(str(answers[0])) > 5000:
            raise ValueError("Answer the question before submitting.")
        review = _review_answer(test["questions"][0], answers[0])
        passed = review["score"] >= PASS_SCORE
        flow.pop("test", None)
        flow.pop("node_id", None)
        if passed:
            state["atoms"][node_id].update({"status": "complete", "test": None, "completion_source": "placement"})
            plan = state.get("teaching_plans", {}).get(chapter["title"]) or {}
            for unit in plan.get("units") or []:
                _recompute_unit_status(state, unit)
            if _chapter_complete(state, chapter):
                flow["active"] = False
                cstate.update({"quiz_complete": True, "placement_passed": True})
        else:
            flow["blocked_id"] = node_id
        _save(document_id, chat_id, state)
        return {**_public(state, graph), "result": {"mode": "node_placement", "passed": passed,
                                                       "node_id": node_id, "review": [review]}}


def chapter_submit(document_id: str, chat_id: str, chapter_title: str,
                   quiz_id: str, answers: list) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if not _chapters_mode(state, graph):
            raise ValueError("Finish onboarding before starting the course.")
        chapter = _find_chapter(state, graph, chapter_title)
        cstate = state["chapters"][chapter["title"]]
        quiz = cstate.get("quiz")
        if not quiz or quiz["id"] != quiz_id:
            raise ValueError("This chapter quiz is no longer active.")
        questions = quiz["questions"]
        if not isinstance(answers, list) or len(answers) != len(questions) or any(not str(a or "").strip() or len(str(a)) > 5000 for a in answers):
            raise ValueError("Answer every question before submitting the chapter quiz.")
        review = [_review_answer(q, a) for q, a in zip(questions, answers)]
        score = round(sum(r["score"] for r in review) / len(review))
        cstate.update({"score": score, "attempts": cstate.get("attempts", 0) + 1,
                       "quiz_complete": score >= PASS_SCORE, "quiz": None})
        _save(document_id, chat_id, state)
        return {**_public(state, graph),
                "result": {"score": score, "total": len(review), "review": review}}


def _onboarding_excerpts(graph: dict) -> list[dict]:
    """Fetch a few real PDF passages so onboarding questions stay grounded in the source."""
    embedded: list[dict] = []
    seen_embedded: set[str] = set()
    for topic in graph.get("topics") or []:
        if not _has_embedded_sources(topic):
            continue
        for chunk in _embedded_source_chunks(topic):
            chunk_id = str(chunk.get("chunk_id") or "")
            if chunk_id and chunk_id in seen_embedded:
                continue
            if chunk_id:
                seen_embedded.add(chunk_id)
            embedded.append(chunk)
            if len(embedded) >= 8:
                return embedded
    if embedded:
        return embedded

    chunk_ids: list[str] = []
    seen: set[str] = set()
    for topic in graph.get("topics") or []:
        for chunk_id in topic.get("chunk_ids") or []:
            value = str(chunk_id)
            if value and value not in seen:
                seen.add(value)
                chunk_ids.append(value)
            if len(chunk_ids) >= 8:
                break
        if len(chunk_ids) >= 8:
            break
    if not chunk_ids:
        return []
    try:
        return [chunk for chunk in _fetch_chunks(graph.get("document_id") or "", chunk_ids)
                if chunk.get("provenance") == "document" and chunk.get("page")]
    except Exception:
        return []


def onboarding_start(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not ob.get("messages"):
            first = onboarding.start(graph, _complete, excerpts=_onboarding_excerpts(graph))
            ob["messages"] = [{"role": "assistant", "content": first["reply"]}]
            ob["status"] = "in_progress"
            _save(document_id, chat_id, state)
        return _public(state, graph)


def onboarding_reply(document_id: str, chat_id: str, message: str) -> dict:
    message = (message or "").strip()
    if not message:
        raise ValueError("Write an answer to continue onboarding.")
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not ob.get("messages"):
            raise ValueError("Start onboarding first.")
        ob["messages"].append({"role": "user", "content": message[:2000]})
        result = onboarding.reply(graph, ob["messages"], _complete, excerpts=_onboarding_excerpts(graph))
        ob["messages"].append({"role": "assistant", "content": result["reply"]})
        ob["profile"] = onboarding.merge_profiles(ob.get("profile") or {}, result.get("profile") or {})
        if result["done"]:
            if not onboarding.has_signal(ob["profile"]):
                # The interview hit its turn cap (or the model omitted the
                # profile): read the conversation back before planning so the
                # roadmap still follows the learner's stated goal.
                ob["profile"] = onboarding.merge_profiles(
                    ob["profile"],
                    onboarding.summarize(graph, ob["messages"], _complete,
                                         excerpts=_onboarding_excerpts(graph)),
                )
            ob["plan"] = onboarding.explicit_prefix_plan(graph, ob["messages"]) or onboarding.build_plan(graph, ob["profile"], _complete)
            ob["status"] = "complete"
            _ensure_placement_eligibility(state, graph)
        _save(document_id, chat_id, state)
        return _public(state, graph)


def onboarding_build(document_id: str, chat_id: str) -> dict:
    graph = _load_graph(document_id)
    with course_lock(_path(document_id, chat_id)):
        state = _state(document_id, chat_id, graph)
        if _is_linear(graph):
            raise ValueError("Onboarding is only used for knowledge-graph courses.")
        ob = _onboarding_state(state)
        if ob.get("status") == "complete":
            return _public(state, graph)
        if not onboarding.has_signal(ob.get("profile") or {}) and any(
            message.get("role") == "user" for message in ob.get("messages", [])
        ):
            ob["profile"] = onboarding.merge_profiles(
                ob.get("profile") or {},
                onboarding.summarize(graph, ob["messages"], _complete,
                                     excerpts=_onboarding_excerpts(graph)),
            )
        ob["plan"] = onboarding.explicit_prefix_plan(graph, ob.get("messages") or []) or onboarding.build_plan(graph, ob["profile"], _complete)
        ob["status"] = "complete"
        _ensure_placement_eligibility(state, graph)
        _save(document_id, chat_id, state)
        return _public(state, graph)
