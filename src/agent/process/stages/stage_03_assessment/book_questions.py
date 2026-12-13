"""Stage 3: build tests from the book's own questions, falling back to its own text.

The learner flow prefers questions the textbook already asks (end-of-chapter
exercises, review questions, numbered problems). Only when no usable book
question exists for a topic do we ask the model to write one, and even then it
must be grounded in the supplied book passages.

The module is deliberately free of database and model imports: callers pass a
``complete_fn(system, user, max_tokens) -> str`` so it stays unit-testable.
"""
from __future__ import annotations

import json
import re
from typing import Callable

CompleteFn = Callable[[str, str, int], str]

MAX_QUESTION_CHARS = 400
MAX_SOURCE_CHARS = 22000
MAX_TEST_QUESTIONS = 15

# ``chunk_pdf`` collapses every page to a single line, so extraction works on
# sentences and numbered items rather than on lines.
_SENTENCE_QUESTION = re.compile(r"(?:^|(?<=[.!?])\s+)([^.!?]{10,400}\?)")
_NUMBERED_QUESTION = re.compile(
    r"(?:^|\s)(?:\d{1,3}|[a-zA-Z])[.)]\s+([^.!?]{10,300}\?)"
)
_NUMBERED_ITEM = re.compile(
    r"(?:^|\s)\d{1,3}[.)]\s+([^.!?]{10,300})(?=[.!]|$)"
)
_EXERCISE_HEADING = re.compile(
    r"\b(?:exercises?|review questions?|problems?|practice questions?|"
    r"discussion questions?|self[- ]?check)\b",
    re.IGNORECASE,
)
_QUESTION_OPENERS = re.compile(
    r"^(?:explain|describe|define|compare|contrast|calculate|compute|what|why|"
    r"how|which|list|give|discuss|show|prove|find|derive|state|identify|name|"
    r"summarize|outline|illustrate|determine|evaluate|analy[sz]e|apply|use|"
    r"write|draw|label|match|choose|select)\b",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    return " ".join(str(text or "").split()).strip()


def _response_tokens(count: int) -> int:
    """Give larger adaptive tests enough room for complete MCQ JSON."""
    return min(10000, 3500 + max(0, int(count) - 5) * 450)


def _norm(text: str) -> str:
    text = _clean(text).lower()
    text = re.sub(r"^\s*(?:\d{1,3}|[a-z])[.)]\s+", "", text)
    return text.rstrip(" .?!:;")


def _is_question(text: str) -> bool:
    if not 10 <= len(text) <= MAX_QUESTION_CHARS:
        return False
    return text.endswith("?") or bool(_QUESTION_OPENERS.match(text))


def find_book_questions(text: str, limit: int = 12) -> list[str]:
    """Return question-like strings already present in the book text.

    Works on both normal text and the single-line chunks produced by
    ``chunk_pdf``. Numbered items are accepted when they end in ``?`` or start
    with an exercise verb (``Explain ...``, ``Calculate ...``).
    """
    text = _clean(text)
    if not text:
        return []

    found: list[str] = []
    for pattern in (_NUMBERED_QUESTION, _SENTENCE_QUESTION, _NUMBERED_ITEM):
        for match in pattern.finditer(text):
            candidate = _clean(match.group(1))
            if candidate and candidate[-1] not in ".!?":
                candidate += "."
            if _is_question(candidate):
                found.append(candidate)

    # Prefer anything that follows an explicit exercise heading.
    heading = _EXERCISE_HEADING.search(text)
    if heading:
        tail = text[heading.end(): heading.end() + 6000]
        for match in _SENTENCE_QUESTION.finditer(tail):
            candidate = _clean(match.group(1))
            if _is_question(candidate):
                found.insert(0, candidate)

    seen: set[str] = set()
    unique: list[str] = []
    for candidate in found:
        key = _norm(candidate)
        if key and key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique[: max(1, int(limit))]


def _json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The assessment agent did not return JSON.")
    return json.loads(raw[start:end + 1])


def _valid_mcq(item: dict) -> dict | None:
    options = item.get("options")
    answer = str(item.get("answer", "")).strip().upper()
    question = _clean(item.get("question", ""))
    if not question or not isinstance(options, dict) or answer not in "ABCD":
        return None
    if not all(letter in options for letter in "ABCD"):
        return None
    return {
        "question": question,
        "options": {letter: _clean(options[letter]) for letter in "ABCD"},
        "answer": answer,
        "explanation": _clean(item.get("explanation", "")),
    }


def _book_mcqs(candidates: list[str], source_text: str, complete_fn: CompleteFn,
               count: int, topic_title: str) -> list[dict]:
    if not candidates:
        return []
    system = (
        "You are an assessment agent. Use only the supplied book text. "
        f"Use as many relevant questions from the candidate list as possible, up to {count}. "
        "Do not create new question stems while usable book questions remain. "
        "Copy each chosen question verbatim from the candidate list; do not rewrite it. "
        "For each chosen question, write four options A-D grounded in the book text, "
        "with exactly one correct answer and plausible distractors. "
        "Return JSON only: {questions:[{question:string, options:{A:string,B:string,"
        "C:string,D:string}, answer:string, explanation:string}]}. "
        "The question field must exactly match one candidate."
    )
    user = json.dumps({
        "topic": topic_title,
        "count": count,
        "candidates": candidates[:15],
        "book_text": source_text[:MAX_SOURCE_CHARS],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, _response_tokens(count)))
    except Exception:
        return []

    allowed = {_norm(candidate): candidate for candidate in candidates}
    questions: list[dict] = []
    seen: set[str] = set()
    for item in data.get("questions", [])[:count]:
        if not isinstance(item, dict):
            continue
        question = _clean(item.get("question", ""))
        key = _norm(question)
        if key not in allowed or key in seen:
            continue
        mcq = _valid_mcq(item)
        if mcq:
            seen.add(key)
            questions.append({**mcq, "question": allowed[key], "origin": "book",
                              "source_quote": allowed[key]})
    return questions


def _generated_mcqs(source_text: str, complete_fn: CompleteFn,
                    count: int, topic_title: str) -> list[dict]:
    if count <= 0:
        return []
    system = (
        "You are an assessment agent. Only when the book provides too few usable questions, "
        "create multiple-choice questions using ONLY the "
        "supplied book text. Do not use outside knowledge and do not invent facts. "
        f"Create up to {count} distinct questions that check understanding of the topic. "
        "Use the full requested count when the supplied passage supports that many distinct questions; "
        "Return JSON only: {questions:[{question:string, options:{A:string,B:string,"
        "C:string,D:string}, answer:string, explanation:string}]}. Each question has "
        "exactly four options and one correct answer letter."
    )
    user = json.dumps({
        "topic": topic_title,
        "count": count,
        "book_text": source_text[:MAX_SOURCE_CHARS],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, _response_tokens(count)))
    except Exception:
        return []

    questions: list[dict] = []
    for item in data.get("questions", [])[:count]:
        if isinstance(item, dict):
            mcq = _valid_mcq(item)
            if mcq:
                questions.append({**mcq, "origin": "generated", "source_quote": ""})
    return questions


def build_questions(source_text: str, book_text: str, complete_fn: CompleteFn,
                    count: int = 3, topic_title: str = "") -> list[dict]:
    """Prefer the book's own questions, then fill gaps from the book's text."""
    count = max(1, min(int(count), MAX_TEST_QUESTIONS))
    candidates = find_book_questions(book_text or source_text, limit=max(count * 3, 12))
    questions = _book_mcqs(candidates, book_text or source_text, complete_fn, count, topic_title)
    if len(questions) < count:
        questions.extend(_generated_mcqs(source_text, complete_fn, count - len(questions), topic_title))
    return questions[:count]
