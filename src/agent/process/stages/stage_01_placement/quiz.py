"""Stage 1: create a document-wide quiz and assess the submitted answers."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from tutor.agent_tools import authorize_document
from knowledge_graph.sources import chunk_store
from knowledge_graph.language import teaching_language, language_instruction
from process.stages.stage_03_assessment import book_questions


def _llm():
    from process.model_client import tutor_client
    return tutor_client()


def _all_text(document_id: str) -> tuple[str, str]:
    authorize_document(document_id)
    return chunk_store.document_text(document_id)


def _complete(system: str, user: str, limit: int = 5000) -> str:
    client, model = _llm()
    reasoning_model = model.lower().split("/")[-1] == "qwen3.8-flash"
    output_limit = max(limit, 8192) if reasoning_model else limit
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system + "\n" + language_instruction()}, {"role": "user", "content": user}],
        temperature=0.2,
        max_tokens=output_limit,
        **({"reasoning_effort": "low"} if reasoning_model else {}),
    )
    return response.choices[0].message.content or ""


def _json(raw: str) -> dict[str, Any]:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The quiz could not be prepared. Please try again.")
    return json.loads(raw[start:end + 1])


def generate(document_id: str, chat_id: str, final: bool = False) -> dict[str, Any]:
    from process.stages.stage_02_adaptive_teaching.course import read
    course = read(document_id, chat_id)
    if final:
        if not course["ready_for_final"]:
            raise ValueError("Complete every atom before taking the final quiz.")
    title = course.get("course") or "Course"
    scope = course.get("learning_scope")
    atoms = course.get("atoms", [])

    def _embedded_text(atom_ids: set[str] | None = None) -> str:
        try:
            from tutor.agent_tools import _load_graph

            graph = _load_graph(document_id)
        except Exception:
            return ""
        parts: list[str] = []
        seen: set[str] = set()
        for topic in graph.get("topics") or []:
            if atom_ids is not None and topic.get("node_id") not in atom_ids:
                continue
            for passage in topic.get("source_passages") or []:
                if not isinstance(passage, dict):
                    continue
                if passage.get("provenance") != "document" or not passage.get("page_number"):
                    continue
                text_value = str(passage.get("text") or "")
                key = f"{passage.get('page_number')}\x1f{text_value}"
                if not text_value.strip() or key in seen:
                    continue
                seen.add(key)
                parts.append(f"[Page {passage.get('page_number')}] {text_value}")
        return "\n\n".join(parts)

    if scope:
        text = _embedded_text({atom.get("node_id") for atom in atoms})
        if not text.strip():
            chunk_ids = list(dict.fromkeys(
                chunk_id for atom in atoms
                for chunk_id in atom.get("source_chunk_ids", [])
            ))
            scoped_chunks = chunk_store.fetch(document_id, chunk_ids)
            scoped_chunks = [chunk for chunk in scoped_chunks if chunk.get("provenance") == "document" and chunk.get("page_number")]
            text = "\n\n".join(
                f"[Page {chunk.get('page_number') or '?'}] {chunk.get('content') or ''}"
                for chunk in scoped_chunks
            )
    else:
        text = _embedded_text()
        if not text.strip():
            text, title = _all_text(document_id)
    if not text.strip():
        raise ValueError("This document has no readable text to quiz.")
    slices = [text[i:i + 24000] for i in range(0, len(text), 24000)]
    questions: list[dict[str, Any]] = []
    for index, excerpt in enumerate(slices):
        topic = f"{title} (section {index + 1}/{len(slices)})"
        word_count = len(re.findall(r"\b[\w'-]+\b", excerpt))
        question_capacity = max(4, (word_count + 149) // 150)
        for question in book_questions.build_questions(excerpt, excerpt, _complete, question_capacity, topic):
            questions.append({**question, "topic": topic})
    questions.sort(key=lambda question: question["origin"] != "book")
    if not questions:
        raise ValueError("The agent did not produce any quiz questions.")
    cleaned = []
    for item in questions:
        if str(item.get("type", "multiple_choice")).lower() in ("explanatory", "open", "text"):
            expected = str(item.get("expected_answer", item.get("answer", ""))).strip()
            if isinstance(item.get("question"), str) and item["question"].strip() and expected:
                cleaned.append({"type": "explanatory", "question": item["question"], "expected_answer": expected,
                                "topic": str(item.get("topic", "Course concepts")),
                                "explanation": str(item.get("explanation", expected))})
            continue
        options = item.get("options", {})
        answer = str(item.get("answer", "")).strip().upper()
        if (isinstance(item.get("question"), str) and all(letter in options for letter in "ABCD")
                and answer in "ABCD"):
            cleaned.append({"type": "multiple_choice", "question": item["question"], "options": {k: str(options[k]) for k in "ABCD"},
                            "answer": answer, "topic": str(item.get("topic", "Course concepts")),
                            "explanation": str(item.get("explanation", ""))})
    if not cleaned:
        raise ValueError("The agent returned an invalid quiz. Please try again.")
    quiz_id = __import__("secrets").token_urlsafe(18)
    base = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[5])) / ".agent_chats" / chat_id / "documents" / document_id
    base.mkdir(parents=True, exist_ok=True)
    (base / f"quiz-{quiz_id}.json").write_text(json.dumps({"title": title, "questions": cleaned, "final": final}, ensure_ascii=False), encoding="utf-8")
    return {"quiz_id": quiz_id, "title": title, "questions": [{k: q[k] for k in ("question", "type", "options", "topic") if k in q} for q in cleaned]}


def assess(document_id: str, chat_id: str, quiz_id: str, answers: list[Any]) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,80}", quiz_id or ""):
        raise ValueError("This quiz session is invalid.")
    base = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[5])) / ".agent_chats" / chat_id / "documents" / document_id
    path = base / f"quiz-{quiz_id}.json"
    quiz = json.loads(path.read_text(encoding="utf-8"))
    if quiz.get("final"):
        from process.stages.stage_02_adaptive_teaching.course import read
        if not read(document_id, chat_id)["ready_for_final"]:
            raise ValueError("Complete every atom before submitting the final quiz.")
    questions = quiz["questions"]
    if len(answers) != len(questions):
        raise ValueError("Answer every question before submitting the quiz.")
    reviewed = []
    for question, answer in zip(questions, answers):
        selected = str(answer or "").strip()
        if not selected or len(selected) > 5000:
            raise ValueError("Answer every question before submitting the quiz.")
        if question.get("type") == "explanatory":
            grade = _json(_complete(
                "You are a fair learning-assessment grader. Accept any answer that demonstrates the expected concept, including different wording or valid alternative examples. Return JSON only: {score: integer 0-100, feedback: short string}.",
                json.dumps({"question": question["question"], "expected_answer": question["expected_answer"],
                            "learner_answer": selected}, ensure_ascii=False), 500))
            score_value = max(0, min(100, int(grade.get("score", 0))))
            reviewed.append({**question, "selected": selected, "correct": score_value >= 60,
                             "score": score_value, "feedback": str(grade.get("feedback", ""))})
        else:
            selected = selected.upper()
            if selected not in "ABCD":
                raise ValueError("Choose an answer for every multiple-choice question.")
            reviewed.append({**question, "selected": selected, "correct": selected == question["answer"],
                             "score": 100 if selected == question["answer"] else 0})
    score = round(sum(item["score"] for item in reviewed) / len(reviewed))
    analysis = _json(_complete(
        "You are a learning assessment coach. Return JSON with summary (string), strengths (array of strings), "
        "gaps (array of strings), recommendations (array of strings). Diagnose patterns from the supplied scored results. "
        "Do not reproduce individual questions or answers.",
        json.dumps({"course": quiz["title"], "score": f"{score}%", "results": [
            {"topic": q["topic"], "score": q["score"], "correct": q["correct"], "expected_concept": q.get("expected_answer", q["explanation"]), "learner_answer": q["selected"] if q.get("type") == "explanatory" else ""} for q in reviewed]}, ensure_ascii=False),
        1800,
    ))
    persian = teaching_language() == "fa"
    lines = [f"# {'ارزیابی آزمون' if persian else 'Quiz assessment'}: {quiz['title']}", "", f"**{'امتیاز' if persian else 'Score'}:** {score}%", "", analysis.get("summary", "")]
    headings = (("نقاط قوت", "strengths"), ("زمینه‌های نیازمند تمرین", "gaps"), ("گام‌های پیشنهادی", "recommendations")) if persian else (("Strengths", "strengths"), ("Areas to work on", "gaps"), ("Recommended next steps", "recommendations"))
    for heading, key in headings:
        lines.extend(["", f"## {heading}"])
        lines.extend(f"- {item}" for item in analysis.get(key, []) if isinstance(item, str))
    report_name = "final-quiz.md" if quiz.get("final") else "quiz.md"
    (base / report_name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    from process.stages.stage_02_adaptive_teaching.course import mark_quiz
    mark_quiz(document_id, chat_id, bool(quiz.get("final")))
    path.unlink(missing_ok=True)
    return {"score": score, "total": len(reviewed), "review": [{"type": q.get("type", "multiple_choice"), "selected": q["selected"], "answer": q.get("answer", q.get("expected_answer", "")), "correct": q["correct"], "score": q["score"], "explanation": q.get("feedback", q.get("explanation", ""))} for q in reviewed], "report_url": f"/api/agent/quiz-report?chat_id={chat_id}&document_id={document_id}&kind={'final' if quiz.get('final') else 'opening'}"}
