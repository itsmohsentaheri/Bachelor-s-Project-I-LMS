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
import re
from difflib import SequenceMatcher
from typing import Callable
from knowledge_graph.language import teaching_language as document_language

CompleteFn = Callable[[str, str, int], str]

MAX_TURNS = 4

_PROFILE_LIST_KEYS = ("goals", "needs", "topics")
_PROFILE_TEXT_KEYS = ("prior_knowledge", "time_budget", "notes")
_PROFILE_KEYS = _PROFILE_LIST_KEYS + _PROFILE_TEXT_KEYS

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

_PERSIAN_FOLLOW_UP_QUESTIONS = (
    "تا چه اندازه با مفاهیم اصلی این موضوع آشنا هستید؟",
    "کدام بخش از مطالب برایتان ناآشناتر یا دشوارتر است؟",
    "ترجیح می‌دهید از مبانی شروع کنید یا به سراغ کاربردهای پیشرفته بروید؟",
    "معمولاً چقدر و چند وقت یک‌بار برای مطالعه زمان دارید؟",
    "توضیح، مثال حل‌شده، تمرین یا ترکیبی از آن‌ها به یادگیری شما کمک می‌کند؟",
    "آیا موضوعی هست که بخواهید از آن بگذرید یا زمان کمتری به آن اختصاص دهید؟",
    "چه چیزی یادگیری این موضوع را برای شما دشوار کرده است؟",
    "آیا نکته دیگری درباره هدف یا نیازهای یادگیری شما وجود دارد؟",
)


def _normalise(text: str) -> str:
    return " ".join(str(text or "").casefold().split()).strip(" ?؟.!\t\n")


def _wants_to_stop(text: str) -> bool:
    answer = _normalise(text)
    return any(phrase in answer for phrase in (
        "no more questions", "stop asking", "start the course", "that's all",
        "that is all", "nothing else to add", "i'm ready to start", "im ready to start",
        "دیگر سوالی ندارم", "دیگر سؤالی ندارم", "سوال دیگری ندارم", "شروع درس", "شروع دوره",
    ))


def _json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The onboarding agent did not return JSON.")
    return json.loads(raw[start:end + 1])


def _complete_json(complete_fn: CompleteFn, system: str, user: str, limit: int) -> dict:
    """Call the model and parse its JSON, retrying with a larger budget.

    Reasoning models spend part of ``max_tokens`` on hidden thinking and can
    return empty or truncated content when the budget is small, so a parse
    failure retries once with room for the answer.
    """
    for budget in (max(limit, 1200), max(limit * 2, 8192)):
        try:
            raw = complete_fn(system, user, budget)
        except Exception:
            continue
        if not raw or not raw.strip():
            continue
        try:
            return _json(raw)
        except Exception:
            continue
    return {}


def _chapters(graph: dict) -> list[str]:
    titles: list[str] = []
    for topic in graph.get("topics", []):
        title = (topic.get("topic") or "").strip()
        if title and title not in titles:
            titles.append(title)
    return titles


def _outline_lines(graph: dict, limit: int = 80) -> list[str]:
    """Compact PDF outline (chapters, topics, objectives) for the onboarding prompt."""
    chapters: dict[str, list[dict]] = {}
    order: list[str] = []
    for topic in graph.get("topics", []):
        chapter = (topic.get("topic") or "Course").strip() or "Course"
        if chapter not in chapters:
            chapters[chapter] = []
            order.append(chapter)
        chapters[chapter].append(topic)
    lines: list[str] = []
    for chapter in order:
        lines.append(f"Chapter: {chapter}")
        for topic in chapters[chapter][:10]:
            title = (topic.get("title") or "").strip()
            objective = (topic.get("learning_objective") or "").strip()
            if title:
                lines.append(f"  - {title}" + (f": {objective}" if objective else ""))
            if len(lines) >= limit:
                return lines
    return lines


def _pdf_context(graph: dict, excerpts: list[dict] | None = None) -> dict:
    """The PDF-derived context the onboarding questions must be based on."""
    context: dict = {
        "course": graph.get("course"),
        "pdf_outline": "\n".join(_outline_lines(graph)),
    }
    if excerpts:
        context["pdf_excerpts"] = [
            {"page": item.get("page"), "text": str(item.get("text") or "")[:1200]}
            for item in excerpts[:8]
        ]
    return context


def _fallback_question(graph: dict, index: int) -> str:
    questions = _PERSIAN_FOLLOW_UP_QUESTIONS if document_language() == "fa" else _FOLLOW_UP_QUESTIONS
    return questions[index % len(questions)]


def _similar_question(question: str, previous: str, graph: dict) -> bool:
    def canonicalize(text: str) -> str:
        normalized = _normalise(text)
        for chapter in sorted(_chapters(graph), key=len, reverse=True):
            normalized = normalized.replace(_normalise(chapter), "topic")
        return normalized

    return SequenceMatcher(None, canonicalize(question), canonicalize(previous)).ratio() >= 0.8


def merge_profiles(*profiles: dict) -> dict:
    """Merge partial profiles from several turns, de-duplicating list fields."""
    merged: dict = {key: [] for key in _PROFILE_LIST_KEYS}
    merged.update({key: "" for key in _PROFILE_TEXT_KEYS})
    for profile in profiles:
        if not isinstance(profile, dict):
            continue
        for key in _PROFILE_LIST_KEYS:
            value = profile.get(key)
            items = value if isinstance(value, list) else ([value] if value else [])
            for item in items:
                text = str(item).strip()
                if text and text not in merged[key]:
                    merged[key].append(text)
        for key in _PROFILE_TEXT_KEYS:
            text = str(profile.get(key) or "").strip()
            if text:
                merged[key] = text
    return merged


def has_signal(profile: dict) -> bool:
    """True when the profile names something the planner can filter on."""
    return any((profile or {}).get(key) for key in _PROFILE_LIST_KEYS)


def placement_eligibility(graph: dict, messages: list[dict], complete_fn: CompleteFn) -> dict | None:
    """Identify explicit prior-knowledge claims, retaining quoted learner evidence."""
    answers = [str(item.get("content") or "").strip() for item in messages if item.get("role") == "user"]
    if not any(answers):
        return {"chapters": [], "node_ids": []}
    topics = graph.get("topics") or []
    chapters = _chapters(graph)
    system = (
        "Identify only material the learner explicitly says they already know in the onboarding conversation. "
        "Use assistant questions as context for answers such as yes, but never treat a question alone as a claim. "
        "Do not infer knowledge from goals, experience level, interest, or a wish to skip material. "
        "A whole chapter is eligible only if the learner clearly claims the entire chapter. "
        "A topic is eligible only if the learner clearly claims that particular topic; do not infer all topics "
        "from a whole-chapter claim. Use only provided original chapter titles and node IDs. "
        "Each item must include an exact nonempty quote from a learner message as evidence. "
        "Return JSON only: {chapters:[{title:string,evidence:string}], "
        "nodes:[{node_id:string,evidence:string}]}. Return empty lists when uncertain."
    )
    data = _complete_json(complete_fn, system, json.dumps({
        "chapters": [{"number": index, "title": title} for index, title in enumerate(chapters, 1)],
        "nodes": [{"node_id": topic.get("node_id"), "title": topic.get("title"),
                   "chapter": topic.get("topic")} for topic in topics],
        "conversation": messages,
    }, ensure_ascii=False), 2000)
    if not isinstance(data.get("chapters"), list) or not isinstance(data.get("nodes"), list):
        return None
    valid_nodes = {str(topic.get("node_id")) for topic in topics if topic.get("node_id")}

    def supported(item: object) -> bool:
        if not isinstance(item, dict):
            return False
        evidence = str(item.get("evidence") or "").strip().casefold()
        return bool(evidence and any(evidence in answer.casefold() for answer in answers))

    return {
        "chapters": list(dict.fromkeys(item["title"] for item in data["chapters"]
                                      if supported(item) and isinstance(item.get("title"), str)
                                      and item["title"] in chapters)),
        "node_ids": list(dict.fromkeys(item["node_id"] for item in data["nodes"]
                                      if supported(item) and isinstance(item.get("node_id"), str)
                                      and item["node_id"] in valid_nodes)),
    }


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


def explicit_prefix_plan(graph: dict, messages: list[dict]) -> dict | None:
    count = None
    numbers = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
               "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    for message in messages:
        if message.get("role") != "user":
            continue
        text = str(message.get("content") or "").casefold()
        match = re.search(r"\bfirst\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:learning\s+)?atoms?\b", text)
        if match and not re.search(r"\b(?:not|never|don't|dont|except|skip|exclude)\b", text[max(0, match.start() - 30):match.start()]):
            value = match.group(1)
            count = int(value) if value.isdigit() else numbers[value]
        persian_match = re.search(r"(\d+)\s+اتم\s+اول", text)
        if persian_match and not re.search(r"(?:نه|نمی|نکن|غیر از)", text[max(0, persian_match.start() - 20):persian_match.start()]):
            count = int(persian_match.group(1))
    topics = graph.get("topics") or []
    if count is None or count <= 0 or not topics:
        return None
    selected_ids = {topic["node_id"] for topic in topics[:count]}
    chapters = _fallback_chapters({**graph, "topics": topics[:count]})
    added = _keep_prerequisites(chapters, _requires(graph))
    selected_ids.update(added)
    skipped = [{"atom_id": topic["node_id"], "title": topic.get("title", ""),
                "chapter": topic.get("topic") or "Course", "reason": "Outside your requested learning scope."}
               for topic in topics if topic["node_id"] not in selected_ids]
    return {"chapters": chapters, "skipped": skipped, "kept_prerequisites": added,
            "edges": _selected_edges(graph, selected_ids),
            "rationale": f"Following your request to study the first {count} atoms, including prerequisites."}


def _title_to_id(graph: dict) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for topic in graph.get("topics", []):
        title = (topic.get("title") or "").strip()
        if title and title not in mapping:
            mapping[title] = topic["node_id"]
    return mapping


def _edges(graph: dict) -> list[dict]:
    """Prerequisite edges the planner may draw from.

    Knowledge-graph uploads publish the linear graph first and keep the
    prerequisite candidates aside (``candidate_prerequisites``) because no
    edges are drawn until onboarding completes. Fall back to ``prerequisites``
    for callers that only have a plain graph.
    """
    return graph.get("candidate_prerequisites") or graph.get("prerequisites") or []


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
    for edge in _edges(graph):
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
    for edge in _edges(graph):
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


def start(graph: dict, complete_fn: CompleteFn,
          excerpts: list[dict] | None = None) -> dict:
    """Ask the first goal question, grounded in the actual PDF content."""
    system = (
        "You are a course onboarding agent. You are given the actual PDF's outline "
        "(chapters, topics, learning objectives) and source excerpts. Your job is to "
        "understand the learner's exact goal: what they want to be able to understand, "
        "do, or solve after studying this PDF, and which of its topics matter to them. "
        "Ask ONE short, natural question that is grounded in the PDF's real topics "
        "(name specific chapters or topics from the outline). Do not ask a generic "
        "question that could fit any course. Return JSON only: "
        "{reply: string, done: boolean, profile: {}}."
    )
    data = _complete_json(complete_fn, system,
                          json.dumps(_pdf_context(graph, excerpts), ensure_ascii=False), 600)
    reply_text = str(data.get("reply") or "").strip()
    if not reply_text or not reply_text.endswith(("?", "؟")):
        chapters = _chapters(graph)
        focus = ", ".join(chapters[:4]) if chapters else ("موضوعات اصلی" if document_language() == "fa" else "its main topics")
        reply_text = (f"این کتاب شامل {focus} است. پس از مطالعه آن می‌خواهید چه چیزی را یاد بگیرید یا انجام دهید؟"
                      if document_language() == "fa" else (
            f"This PDF covers {focus}. What do you want to be able to understand or do "
            "after studying it, and which of these topics matter most to you?"
        ))
    return {"reply": reply_text, "done": False, "profile": {}}


def reply(graph: dict, messages: list[dict], complete_fn: CompleteFn,
          excerpts: list[dict] | None = None) -> dict:
    """Continue the interview and signal when the profile is ready."""
    user_messages = [message for message in messages if message.get("role") == "user"]
    user_turns = len(user_messages)
    fallback_index = min(max(user_turns - 1, 0), len(_FOLLOW_UP_QUESTIONS) - 1)
    system = (
        "You are a course onboarding agent. Learn the learner's exact goal: what they "
        "want to be able to understand, do, or solve after studying this PDF, and which "
        "of its topics matter to them. Ground every question in the actual PDF outline "
        "and excerpts when relevant. Ask ONE short, natural question at a time. "
        "Vary the purpose of each question: goal, prior knowledge, focus, or study time. "
        "Never repeat the same question with a different chapter name or ask about every "
        "chapter. Accept 'no' and 'not sure' without pressing for the same detail. "
        "As soon as the goal and scope are clear, set done=true and give a "
        "brief summary; do not pad the conversation. Do not ask for information the "
        "learner already gave. On every turn fill profile with what you have learned "
        "so far (partial is fine). Return JSON only: {reply:string, done:boolean, profile:"
        "{goals:[], needs:[], topics:[], prior_knowledge:string, time_budget:string, "
        "notes:string}}."
    )
    context = _pdf_context(graph, excerpts)
    context.update({
        "turn": user_turns,
        "max_turns": MAX_TURNS,
        "conversation": messages[-14:],
    })
    user = json.dumps(context, ensure_ascii=False)
    data = _complete_json(complete_fn, system, user, 1200)

    done = bool(data.get("done")) or user_turns >= MAX_TURNS
    profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    reply_text = str(data.get("reply") or "").strip()
    if not reply_text:
        reply_text = (("ممنون، اطلاعات کافی برای ساخت مسیر یادگیری دارم." if done else "چه چیز دیگری در این درس برایتان مهم است؟")
                      if document_language() == "fa" else
                      ("Thanks — I have enough to build your roadmap." if done else "What else matters to you in this course?"))
    latest_answer = str(user_messages[-1].get("content") or "") if user_messages else ""
    done = done or _wants_to_stop(latest_answer)
    prior_questions = {
        _normalise(str(message.get("content") or ""))
        for message in messages if message.get("role") == "assistant"
    }
    if done:
        if not reply_text or reply_text.endswith(("?", "؟")):
            reply_text = ("ممنون، اطلاعات کافی برای تنظیم مسیر یادگیری شما دارم." if document_language() == "fa" else "Thanks. I have enough to shape your course around what you shared.")
    elif (not reply_text or not reply_text.endswith(("?", "؟"))
          or any(_similar_question(reply_text, previous, graph) for previous in prior_questions)):
        for offset in range(len(_FOLLOW_UP_QUESTIONS)):
            candidate = _fallback_question(graph, fallback_index + offset)
            if not any(_similar_question(candidate, previous, graph) for previous in prior_questions):
                reply_text = candidate
                break
        else:
            done = True
            reply_text = ("ممنون، اطلاعات کافی برای تنظیم مسیر یادگیری شما دارم." if document_language() == "fa" else "Thanks. I have enough to shape your course around what you shared.")
    return {"reply": reply_text, "done": done, "profile": profile}


def summarize(graph: dict, messages: list[dict], complete_fn: CompleteFn,
              excerpts: list[dict] | None = None) -> dict:
    """Extract the learner profile from the whole interview.

    Used when the interview ends (including at the turn cap) without the
    per-turn replies carrying a usable profile, so the plan is still built from
    the learner's stated goals instead of silently using the full course.
    """
    system = (
        "You extract a learner profile from an onboarding conversation. Read the "
        "whole conversation with the PDF outline and excerpts, then state the "
        "learner's exact goal (what they want to understand, do, or solve), their "
        "needs, the specific topics to focus on or skip, prior knowledge, and "
        "available time. Use the learner's own words and do not invent goals. "
        "Return JSON only: {goals:[], needs:[], topics:[], prior_knowledge:string, "
        "time_budget:string, notes:string}."
    )
    context = _pdf_context(graph, excerpts)
    context["conversation"] = messages[-16:]
    data = _complete_json(complete_fn, system, json.dumps(context, ensure_ascii=False), 800)
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in _PROFILE_KEYS if key in data}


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
        "prerequisites": _edges(graph)[:200],
    }, ensure_ascii=False)
    data = _complete_json(complete_fn, system, user, 3000)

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
