"""Stage 0: adaptive onboarding interview and personalized knowledge-tree planning.

Knowledge-graph courses start by drawing out the learner's goals, needs, and
the material that matters to them through a short conversation. The resulting
profile is then used to select and order the published atoms into a personal
course plan.

No database or model imports live here: callers pass a
``complete_fn(system, user, max_tokens) -> str`` so the module stays testable.
"""
from __future__ import annotations

import json
from typing import Callable

CompleteFn = Callable[[str, str, int], str]

MAX_TURNS = 8

_FOLLOW_UP_QUESTIONS = (
    "How familiar are you with the main ideas in this subject so far?",
    "Which topic in the course outline feels most unfamiliar or difficult?",
    "Would you prefer to start with foundations, or move quickly into harder applications?",
    "How much time can you usually spend studying, and how often?",
    "What helps you learn best: explanations, worked examples, practice questions, or a mix?",
    "Are there any topics you would like to skip or spend less time on?",
    "What has made this subject challenging for you before, if anything?",
    "Is there anything else about your goals or learning needs I should account for?",
)


def _normalise(text: str) -> str:
    return " ".join(str(text or "").casefold().split()).strip(" ?.!\t\n")


def _wants_to_stop(text: str) -> bool:
    answer = _normalise(text)
    return any(phrase in answer for phrase in (
        "no more questions", "stop asking", "start the course", "that's all",
        "that is all", "nothing else to add", "i'm ready to start", "im ready to start",
    ))


def _json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The onboarding agent did not return JSON.")
    return json.loads(raw[start:end + 1])


def _chapters(graph: dict) -> list[str]:
    titles: list[str] = []
    for topic in graph.get("topics", []):
        title = (topic.get("topic") or "").strip()
        if title and title not in titles:
            titles.append(title)
    return titles


def _fallback_chapters(graph: dict) -> list[dict]:
    chapters: list[dict] = []
    by_title: dict[str, dict] = {}
    for topic in graph.get("topics", []):
        title = (topic.get("topic") or "").strip() or "Course"
        chapter = by_title.get(title)
        if chapter is None:
            chapter = {"title": title, "atom_ids": [], "why": "Original course order"}
            by_title[title] = chapter
            chapters.append(chapter)
        chapter["atom_ids"].append(topic["node_id"])
    return chapters


def _title_to_id(graph: dict) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for topic in graph.get("topics", []):
        title = (topic.get("title") or "").strip()
        if title and title not in mapping:
            mapping[title] = topic["node_id"]
    return mapping


def _resolve_edge(edge: dict, title_to_id: dict[str, str]) -> tuple[str, str] | None:
    """Return ``(prerequisite_id, dependent_id)`` for a graph edge.

    Prefer the stable ids the graph loader supplies and fall back to resolving
    titles so callers that only have title edges still work.
    """
    if not isinstance(edge, dict):
        return None
    prereq = edge.get("prerequisite_id") or title_to_id.get((edge.get("prerequisite") or "").strip())
    dependent = edge.get("dependent_id") or title_to_id.get((edge.get("topic") or "").strip())
    if not prereq or not dependent or prereq == dependent:
        return None
    return str(prereq), str(dependent)


def _requires(graph: dict) -> dict[str, list[str]]:
    """Map each atom id to the atom ids it depends on."""
    title_to_id = _title_to_id(graph)
    requires: dict[str, list[str]] = {}
    for edge in graph.get("prerequisites", []):
        resolved = _resolve_edge(edge, title_to_id)
        if resolved is None:
            continue
        prereq, dependent = resolved
        needs = requires.setdefault(dependent, [])
        if prereq not in needs:
            needs.append(prereq)
    return requires


def _selected_edges(graph: dict, selected_ids: set[str]) -> list[dict]:
    """Prerequisite edges whose two endpoints are both in the selected set.

    The adaptive plan is an induced subgraph of the published graph: an edge is
    kept only when the learner will actually study both atoms, so the drawn
    graph never points at a node that was pruned from the plan.
    """
    title_to_id = _title_to_id(graph)
    edges: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for edge in graph.get("prerequisites", []):
        resolved = _resolve_edge(edge, title_to_id)
        if resolved is None:
            continue
        prereq, dependent = resolved
        if prereq not in selected_ids or dependent not in selected_ids:
            continue
        if (prereq, dependent) in seen:
            continue
        seen.add((prereq, dependent))
        edges.append({
            "prerequisite_id": prereq,
            "dependent_id": dependent,
            "prerequisite": edge.get("prerequisite") or "",
            "topic": edge.get("topic") or "",
            "rationale": edge.get("rationale") or "",
        })
    return edges


def _closure(node: str, requires: dict[str, list[str]]) -> set[str]:
    """Every atom ``node`` transitively depends on."""
    result: set[str] = set()
    stack = list(requires.get(node, ()))
    while stack:
        prereq = stack.pop()
        if prereq in result:
            continue
        result.add(prereq)
        stack.extend(requires.get(prereq, ()))
    return result


def _prerequisite_order(atom_ids: list[str], requires: dict[str, list[str]]) -> list[str]:
    """Dependencies before dependents (DFS post-order)."""
    order: list[str] = []
    seen: set[str] = set()

    def visit(node: str) -> None:
        if node in seen:
            return
        seen.add(node)
        for prereq in requires.get(node, ()):
            visit(prereq)
        order.append(node)

    for atom_id in atom_ids:
        visit(atom_id)
    return order


def _keep_prerequisites(chapters: list[dict], requires: dict[str, list[str]]) -> list[str]:
    """Re-insert the prerequisites of selected atoms so no lesson has a gap.

    Returns the atom ids that were added back, in teaching order.
    """
    flat = [atom_id for chapter in chapters for atom_id in chapter["atom_ids"]]
    selected = set(flat)
    needed: list[str] = []
    for atom_id in flat:
        for prereq in _closure(atom_id, requires):
            if prereq not in selected and prereq not in needed:
                needed.append(prereq)
    if not needed:
        return []
    needed_set = set(needed)
    added: list[str] = []
    # Dependents first: each prerequisite lands just before the first atom that
    # needs it, so chains such as A -> B -> C come out in teaching order.
    for prereq in reversed(_prerequisite_order(flat, requires)):
        if prereq not in needed_set or prereq in added:
            continue
        for chapter in chapters:
            target = next((atom_id for atom_id in chapter["atom_ids"]
                           if prereq in _closure(atom_id, requires)), None)
            if target is not None:
                chapter["atom_ids"].insert(chapter["atom_ids"].index(target), prereq)
                added.append(prereq)
                break
    return added


def start(graph: dict, complete_fn: CompleteFn) -> dict:
    """Return the first question immediately; later turns can use the LLM."""
    course = str(graph.get("course") or "this course").strip()
    reply = (f"What would you like to get out of {course}, and are there any topics "
             "you especially want to focus on?")
    return {"reply": reply, "done": False, "profile": {}}


def reply(graph: dict, messages: list[dict], complete_fn: CompleteFn) -> dict:
    """Continue the interview and signal when the profile is ready."""
    user_messages = [message for message in messages if message.get("role") == "user"]
    user_turns = len(user_messages)
    fallback_index = min(max(user_turns - 1, 0), len(_FOLLOW_UP_QUESTIONS) - 1)
    system = (
        "You are a course onboarding agent. Learn the learner's goals, needs, "
        "prior knowledge, available time, and which parts of the course matter to them. "
        "Ask ONE short, natural question at a time; never dump a questionnaire. "
        "Ask about a different aspect of the learner's goals, prior knowledge, topics, "
        "difficulty, study time, preferred learning style, or scope on each turn. "
        "Do not repeat or paraphrase a question already asked. Keep asking until turn 8, "
        "unless the learner clearly asks to stop. On the final turn, set done=true, write "
        "a brief summary in reply, and fill profile. Do not ask for information already given. "
        "Return JSON only: {reply:string, done:boolean, profile:{goals:[], needs:[], "
        "topics:[], prior_knowledge:string, time_budget:string, notes:string}}."
    )
    user = json.dumps({
        "course": graph.get("course"),
        "chapters": _chapters(graph),
        "turn": user_turns,
        "max_turns": MAX_TURNS,
        "conversation": messages[-14:],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, 1200))
    except Exception:
        data = {}

    done = bool(data.get("done")) or user_turns >= MAX_TURNS
    profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    reply_text = str(data.get("reply") or "").strip()
    if not reply_text:
        reply_text = ("Thanks — I have enough to build your roadmap." if done
                      else "What else matters to you in this course?")
    latest_answer = str(user_messages[-1].get("content") or "") if user_messages else ""
    done = user_turns >= MAX_TURNS or _wants_to_stop(latest_answer)
    prior_questions = {
        _normalise(str(message.get("content") or ""))
        for message in messages if message.get("role") == "assistant"
    }
    if done:
        if not reply_text or reply_text.endswith("?"):
            reply_text = "Thanks. I have enough to shape your course around what you shared."
    elif (not reply_text or not reply_text.endswith("?")
          or _normalise(reply_text) in prior_questions):
        reply_text = _FOLLOW_UP_QUESTIONS[fallback_index]
    return {"reply": reply_text, "done": done, "profile": profile}


def build_plan(graph: dict, profile: dict, complete_fn: CompleteFn) -> dict:
    """Select, prune, and order atoms into a personalized knowledge tree.

    Pruning is driven by the goals and needs the onboarding interview captured:
    atoms that do not serve those goals are skipped, but their prerequisites are
    always kept so the learner is never asked to study an atom whose foundations
    were pruned away. The returned plan is an induced subgraph: ``edges`` holds
    only prerequisite links whose two endpoints are both in the selected atoms.
    """
    if not any(profile.get(key) for key in ("goals", "needs", "topics")):
        chapters = _fallback_chapters(graph)
        selected = {atom_id for chapter in chapters for atom_id in chapter["atom_ids"]}
        return {"chapters": chapters, "skipped": [],
                "kept_prerequisites": [],
                "edges": _selected_edges(graph, selected),
                "rationale": "No learner goals were captured; using the full course."}
    atoms = [{
        "node_id": topic["node_id"],
        "title": topic["title"],
        "chapter": topic.get("topic") or "",
        "objective": topic.get("learning_objective") or "",
    } for topic in graph.get("topics", [])]
    system = (
        "You are a curriculum planner. Build a personalized knowledge tree for this "
        "learner using ONLY the provided atoms. The learner's goals and needs are the "
        "filter: select ONLY the atoms that directly serve those goals or needs. Do not "
        "include atoms merely because they share a chapter or seem generally useful. The "
        "system automatically adds any prerequisite atoms a selected atom needs, so you "
        "do not need to include prerequisites unless they also directly serve the goals. "
        "Order the selected atoms for learning and group them into chapters or phases. "
        "Prerequisites come before dependents. If the goals are broad and genuinely cover "
        "the whole course, include every atom. Never invent atom ids. "
        "Return JSON only: {chapters:[{title:string, atom_ids:[string], why:string}], "
        "skipped:[{atom_id:string, reason:string}], rationale:string}."
    )
    user = json.dumps({
        "course": graph.get("course"),
        "learner_goals": profile.get("goals", []),
        "learner_needs": profile.get("needs", []),
        "learner_topics": profile.get("topics", []),
        "prior_knowledge": profile.get("prior_knowledge", ""),
        "time_budget": profile.get("time_budget", ""),
        "profile": profile,
        "atoms": atoms[:400],
        "prerequisites": graph.get("prerequisites", [])[:200],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, 3000))
    except Exception:
        data = {}

    valid = {atom["node_id"] for atom in atoms}
    seen: set[str] = set()
    chapters: list[dict] = []
    for item in data.get("chapters") or []:
        if not isinstance(item, dict):
            continue
        atom_ids = []
        for atom_id in item.get("atom_ids") or []:
            if atom_id in valid and atom_id not in seen:
                atom_ids.append(atom_id)
                seen.add(atom_id)
        if atom_ids:
            chapters.append({
                "title": str(item.get("title") or f"Phase {len(chapters) + 1}"),
                "atom_ids": atom_ids,
                "why": str(item.get("why") or ""),
            })
    if not chapters:
        fallback = _fallback_chapters(graph)
        selected = {atom_id for chapter in fallback for atom_id in chapter["atom_ids"]}
        return {"chapters": fallback,
                "skipped": [], "kept_prerequisites": [],
                "edges": _selected_edges(graph, selected),
                "rationale": "The planner returned no usable chapters; using the full course."}

    added = _keep_prerequisites(chapters, _requires(graph))
    selected = {atom_id for chapter in chapters for atom_id in chapter["atom_ids"]}
    edges = _selected_edges(graph, selected)
    reasons: dict[str, str] = {}
    for item in data.get("skipped") or []:
        if isinstance(item, dict) and item.get("atom_id") in valid:
            reasons[item["atom_id"]] = str(item.get("reason") or "").strip()
    skipped = [{
        "atom_id": atom["node_id"],
        "title": atom["title"],
        "chapter": atom["chapter"],
        "reason": reasons.get(atom["node_id"]) or "Not needed for your stated goals.",
    } for atom in atoms if atom["node_id"] not in selected]
    return {"chapters": chapters, "skipped": skipped, "kept_prerequisites": added,
            "edges": edges, "rationale": str(data.get("rationale") or "")}
