"""Stage 1: create a document-wide quiz and assess the submitted answers."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from agent_tools import authorize_document
from knowledge_graph.db.models import BookChunk
from knowledge_graph.db.session import SessionLocal


def _llm():
    from agent_chat import _client
    return _client()


def _all_text(document_id: str) -> tuple[str, str]:
    authorize_document(document_id)
    db = SessionLocal()
    try:
        rows = (db.query(BookChunk.page_number, BookChunk.content, BookChunk.source_title)
                .filter(BookChunk.source_id == document_id)
                .order_by(BookChunk.id).all())
        return "\n\n".join(f"[Page {page or '?'}]\n{text}" for page, text, _ in rows), (rows[0].source_title if rows else "Uploaded document")
    finally:
        db.close()


def _complete(system: str, user: str, limit: int = 5000) -> str:
    client, model = _llm()
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.2,
        max_tokens=limit,
    )
    return response.choices[0].message.content or ""


def _json(raw: str) -> dict[str, Any]:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The quiz could not be prepared. Please try again.")
    return json.loads(raw[start:end + 1])


def generate(document_id: str, chat_id: str, final: bool = False) -> dict[str, Any]:
    if final:
        from process.stages.stage_02_03_course import read
        if not read(document_id, chat_id)["ready_for_final"]:
            raise ValueError("Complete every atom before taking the final quiz.")
    text, title = _all_text(document_id)
    if not text.strip():
        raise ValueError("This document has no readable text to quiz.")
    # Send the complete extracted document to the quiz writer, in bounded slices
    # for very large books, then merge questions so every portion is sampled.
    slices = [text[i:i + 24000] for i in range(0, len(text), 24000)]
    questions: list[dict[str, Any]] = []
    for index, excerpt in enumerate(slices):
        data = _json(_complete(
            "Create multiple-choice assessment questions based only on the supplied course text. "
            "Return JSON: {questions:[{question:string, options:{A:string,B:string,C:string,D:string}, "
            "answer:string, topic:string, explanation:string}]}. Each question has exactly four options, "
            "one correct answer letter, plausible distractors, and a concise explanation. Do not include markdown.",
            f"Document: {title}. Section {index + 1}/{len(slices)}. Create up to 8 varied questions sampling the key concepts in this section.\n\n{excerpt}",
            5000,
        ))
        questions.extend(data.get("questions", []))
    if not questions:
        raise ValueError("The agent did not produce any quiz questions.")
    cleaned = []
    for item in questions[:40]:
        options = item.get("options", {})
        answer = str(item.get("answer", "")).strip().upper()
        if (isinstance(item.get("question"), str) and all(letter in options for letter in "ABCD")
                and answer in "ABCD"):
            cleaned.append({"question": item["question"], "options": {k: str(options[k]) for k in "ABCD"},
                            "answer": answer, "topic": str(item.get("topic", "Course concepts")),
                            "explanation": str(item.get("explanation", ""))})
    if not cleaned:
        raise ValueError("The agent returned an invalid quiz. Please try again.")
    quiz_id = __import__("secrets").token_urlsafe(18)
    base = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])) / ".agent_chats" / chat_id / "documents" / document_id
    base.mkdir(parents=True, exist_ok=True)
    (base / f"quiz-{quiz_id}.json").write_text(json.dumps({"title": title, "questions": cleaned, "final": final}, ensure_ascii=False), encoding="utf-8")
    return {"quiz_id": quiz_id, "title": title, "questions": [{k: q[k] for k in ("question", "options", "topic")} for q in cleaned]}


def assess(document_id: str, chat_id: str, quiz_id: str, answers: list[Any]) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,80}", quiz_id or ""):
        raise ValueError("This quiz session is invalid.")
    base = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])) / ".agent_chats" / chat_id / "documents" / document_id
    path = base / f"quiz-{quiz_id}.json"
    quiz = json.loads(path.read_text(encoding="utf-8"))
    if quiz.get("final"):
        from process.stages.stage_02_03_course import read
        if not read(document_id, chat_id)["ready_for_final"]:
            raise ValueError("Complete every atom before submitting the final quiz.")
    questions = quiz["questions"]
    if len(answers) != len(questions):
        raise ValueError("Answer every question before submitting the quiz.")
    reviewed = []
    for question, answer in zip(questions, answers):
        selected = str(answer).strip().upper()
        if selected not in "ABCD":
            raise ValueError("Choose an answer for every question.")
        reviewed.append({**question, "selected": selected, "correct": selected == question["answer"]})
    score = sum(item["correct"] for item in reviewed)
    analysis = _json(_complete(
        "You are a learning assessment coach. Return JSON with summary (string), strengths (array of strings), "
        "gaps (array of strings), recommendations (array of strings). Diagnose patterns from the supplied scored results. "
        "Do not reproduce individual questions or answers.",
        json.dumps({"course": quiz["title"], "score": f"{score}/{len(reviewed)}", "results": [
            {"topic": q["topic"], "correct": q["correct"], "expected_concept": q["explanation"]} for q in reviewed]}, ensure_ascii=False),
        1800,
    ))
    lines = [f"# Quiz assessment: {quiz['title']}", "", f"**Score:** {score}/{len(reviewed)} ({round(score * 100 / len(reviewed))}%)", "", analysis.get("summary", "")]
    for heading, key in (("Strengths", "strengths"), ("Areas to work on", "gaps"), ("Recommended next steps", "recommendations")):
        lines.extend(["", f"## {heading}"])
        lines.extend(f"- {item}" for item in analysis.get(key, []) if isinstance(item, str))
    report_name = "final-quiz.md" if quiz.get("final") else "quiz.md"
    (base / report_name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    from process.stages.stage_02_03_course import mark_quiz
    mark_quiz(document_id, chat_id, bool(quiz.get("final")))
    path.unlink(missing_ok=True)
    return {"score": score, "total": len(reviewed), "review": [{"selected": q["selected"], "answer": q["answer"], "explanation": q["explanation"]} for q in reviewed], "report_url": f"/api/agent/quiz-report?chat_id={chat_id}&document_id={document_id}&kind={'final' if quiz.get('final') else 'opening'}"}
