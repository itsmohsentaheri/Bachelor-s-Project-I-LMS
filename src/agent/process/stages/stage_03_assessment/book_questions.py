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
import logging
import re
from typing import Callable
from knowledge_graph.language import detect_language, teaching_language

CompleteFn = Callable[[str, str, int], str]
_LOGGER = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 400
MAX_SOURCE_CHARS = 22000
# ``chunk_pdf`` collapses every page to a single line, so extraction works on
# sentences and numbered items rather than on lines.
_SENTENCE_QUESTION = re.compile(r"(?:^|(?<=[.!?؟])\s+)([^.!?؟]{10,400}[?؟])")
_NUMBERED_QUESTION = re.compile(
    r"(?:^|\s)(?:\d{1,3}|[a-zA-Z])[.)،]\s*([^.!?؟]{10,300}[?؟])"
)
_NUMBERED_ITEM = re.compile(
    r"(?:^|\s)\d{1,3}[.)،]\s*([^.!?؟]{10,300})(?=[.!؟?]|$)"
)
_EXERCISE_HEADING = re.compile(
    r"\b(?:exercises?|review questions?|problems?|practice questions?|"
    r"discussion questions?|self[- ]?check)\b|(?:تمرین(?:‌ها| ها)?|پرسش(?:‌ها| ها)?|سوال(?:ات)?|سؤال(?:ات)?|مسائل)",
    re.IGNORECASE,
)
_QUESTION_OPENERS = re.compile(
    r"^(?:explain|describe|define|compare|contrast|calculate|compute|what|why|"
    r"how|which|list|give|discuss|show|prove|find|derive|state|identify|name|"
    r"summarize|outline|illustrate|determine|evaluate|analy[sz]e|apply|use|"
    r"write|draw|label|match|choose|select)\b|^(?:توضیح دهید|شرح دهید|تعریف کنید|مقایسه کنید|محاسبه کنید|بیابید|بنویسید|نام ببرید|چرا|چگونه|کدام|چه)\b",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    return " ".join(str(text or "").split()).strip()


def _response_tokens(count: int) -> int:
    """Give larger adaptive tests enough room for complete MCQ JSON."""
    return min(10000, 3500 + max(0, int(count) - 5) * 450)


def _norm(text: str) -> str:
    text = _clean(text).lower()
    text = re.sub(r"^\s*(?:\d{1,3}|[a-z])[.)،]\s*", "", text)
    return text.rstrip(" .?؟!:؛")


def _is_question(text: str) -> bool:
    if not 10 <= len(text) <= MAX_QUESTION_CHARS:
        return False
    return (text.endswith(("?", "؟")) or bool(_QUESTION_OPENERS.match(text))
            or bool(re.search(r"(?:توضیح دهید|شرح دهید|تعریف کنید|مقایسه کنید|محاسبه کنید|بنویسید|نام ببرید)[.!]?$", text)))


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
            if candidate and candidate[-1] not in ".!?؟":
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
    if start >= 0 and end >= start:
        try:
            return json.loads(raw[start:end + 1])
        except json.JSONDecodeError:
            pass
    match = re.search(r'"questions"\s*:\s*\[', raw)
    if not match:
        raise ValueError("The assessment agent did not return JSON.")
    decoder = json.JSONDecoder()
    position = match.end()
    questions = []
    while position < len(raw):
        while position < len(raw) and raw[position] in " \t\r\n,":
            position += 1
        try:
            item, position = decoder.raw_decode(raw, position)
        except (ValueError, IndexError):
            break
        if isinstance(item, dict):
            questions.append(item)
    if not questions:
        raise ValueError("The assessment agent returned no complete questions.")
    _LOGGER.warning("Recovered %s complete questions from an incomplete assessment response.", len(questions))
    return {"questions": questions}


def _valid_mcq(item: dict) -> dict | None:
    question = _clean(item.get("question", ""))
    if str(item.get("type", "multiple_choice")).lower() in ("explanatory", "open", "text"):
        expected = _clean(item.get("expected_answer", item.get("answer", "")))
        if not question or not expected:
            return None
        return {"type": "explanatory", "question": question, "expected_answer": expected,
                "explanation": _clean(item.get("explanation", expected))}
    options = item.get("options")
    answer = str(item.get("answer", "")).strip().upper()
    if not question or not isinstance(options, dict) or answer not in {"A", "B", "C", "D"}:
        return None
    if not all(letter in options for letter in "ABCD"):
        return None
    cleaned_options = {letter: _clean(options[letter]) for letter in "ABCD"}
    if any(not value for value in cleaned_options.values()) or len({value.casefold() for value in cleaned_options.values()}) != 4:
        return None
    return {
        "question": question,
        "options": cleaned_options,
        "answer": answer,
        "explanation": _clean(item.get("explanation", "")),
    }


def _book_mcqs(candidates: list[str], source_text: str, complete_fn: CompleteFn,
               count: int, topic_title: str) -> list[dict]:
    if not candidates:
        return []
    target_language = teaching_language()
    translate = target_language in ("fa", "en") and any(
        detect_language([candidate]) not in (None, target_language) for candidate in candidates
    )
    system = (
        "You are an assessment agent. Use only the supplied book text. "
        f"Use the candidate list to assess the distinct concepts in the supplied material. The value {count} "
        "is only a planning estimate, not a fixed question count or a strict cap: choose the number that gives "
        "useful coverage, include more when the source supports more distinct questions, and never pad with "
        "duplicates or weak questions. "
        "Do not create new question stems while usable book questions remain. "
        + ("Translate each chosen question into the requested language, preserving its meaning. "
           "Include source_question copied verbatim from the candidate list for each question. "
           if translate else "Copy each chosen question verbatim from the candidate list; do not rewrite it. ") +
        "For each question choose type multiple_choice or explanatory. Use explanatory for prompts "
        "that invite broad answers such as explain, compare, or discuss; provide expected_answer and "
        "a grading explanation. Otherwise use four options A-D with one correct answer. "
        "For multiple-choice questions, deliberately vary the correct answer letter across the batch: "
        "distribute correct answers as evenly as possible among A, B, C, and D, and never reuse a "
        "letter until each other letter has been used when the batch has at least four such questions. "
        "For smaller batches, use distinct correct letters whenever possible. Randomize the target-letter "
        "order instead of repeating a fixed sequence, and place each correct option at its assigned letter "
        "while keeping all distractors plausible. Do not make A the default correct answer. "
        "Return JSON only: {questions:[{question:string, options:{A:string,B:string,"
        "C:string,D:string}, answer:string, expected_answer:string, type:string, explanation:string}]}. "
        + ("The source_question field must exactly match one candidate." if translate else
           "The question field must exactly match one candidate.")
    )
    user = json.dumps({
        "topic": topic_title,
        "count": count,
        "candidates": candidates,
        "book_text": source_text[:MAX_SOURCE_CHARS],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, _response_tokens(count)))
    except Exception:
        _LOGGER.warning("Could not prepare book questions for %s.", topic_title, exc_info=True)
        return []

    allowed = {_norm(candidate): candidate for candidate in candidates}
    questions: list[dict] = []
    seen: set[str] = set()
    for item in data.get("questions", []):
        if not isinstance(item, dict):
            continue
        question = _clean(item.get("question", ""))
        key = _norm(item.get("source_question", "") if translate else question)
        if key not in allowed or key in seen:
            continue
        mcq = _valid_mcq(item)
        if mcq:
            seen.add(key)
            questions.append({**mcq, "question": question if translate else allowed[key], "origin": "book",
                              "source_quote": allowed[key]})
    return questions


def _generated_mcqs(source_text: str, complete_fn: CompleteFn,
                    count: int, topic_title: str) -> list[dict]:
    if count <= 0:
        return []
    system = (
        "You are an assessment agent. Only when the book provides too few usable questions, "
        "create a mix of multiple_choice and explanatory questions using ONLY the "
        "supplied book text. Do not use outside knowledge and do not invent facts. "
        f"The value {count} is only a planning estimate, not a fixed question count or strict cap. "
        "Choose how many distinct questions are needed to assess the important concepts in the supplied "
        "material. Include more than the estimate when the source supports more useful questions; do not "
        "pad with duplicates, trivial recall, or unsupported questions. "
        "Use explanatory questions when several valid responses are possible and provide an expected_answer "
        "as a grading rubric. For multiple-choice questions, deliberately vary the correct answer letter "
        "across the batch: distribute correct answers as evenly as possible among A, B, C, and D, and "
        "never reuse a letter until each other letter has been used when the batch has at least four "
        "multiple-choice questions. For smaller batches, use distinct correct letters whenever possible. "
        "Randomize the target-letter order rather than using a fixed sequence, place the correct choice at "
        "its assigned letter, and do not make A the default. Return JSON only: {questions:[{type:string, question:string, "
        "options:{A:string,B:string,C:string,D:string}, answer:string, expected_answer:string, explanation:string}]}"
    )
    user = json.dumps({
        "topic": topic_title,
        "count": count,
        "book_text": source_text[:MAX_SOURCE_CHARS],
    }, ensure_ascii=False)
    try:
        data = _json(complete_fn(system, user, _response_tokens(count)))
    except Exception:
        _LOGGER.warning("Could not generate questions for %s.", topic_title, exc_info=True)
        return []

    questions: list[dict] = []
    for item in data.get("questions", []):
        if isinstance(item, dict):
            mcq = _valid_mcq(item)
            if mcq:
                questions.append({**mcq, "origin": "generated", "source_quote": ""})
    return questions


def build_questions(source_text: str, book_text: str, complete_fn: CompleteFn,
                    count: int = 3, topic_title: str = "") -> list[dict]:
    """Prefer the book's own questions, then fill gaps from the book's text."""
    count = max(1, int(count))
    candidates = find_book_questions(book_text or source_text, limit=max(count * 3, 12))
    questions = _book_mcqs(candidates, book_text or source_text, complete_fn, count, topic_title)
    if len(questions) < count:
        questions.extend(_generated_mcqs(source_text, complete_fn, count - len(questions), topic_title))
    unique = []
    seen = set()
    for question in questions:
        key = _norm(question["question"])
        if key not in seen:
            seen.add(key)
            unique.append(question)
    return unique
