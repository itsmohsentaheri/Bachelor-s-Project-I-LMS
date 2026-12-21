"""Code-owned blueprint and interactive tutoring state (prompt version 1)."""
from __future__ import annotations

import json
import re


def blueprint(unit, sources, prerequisites, language):
    if language not in ("fa", "en"):
        raise ValueError("Teaching language must be fa or en.")
    depth = unit.get("teaching_depth", "standard")
    text = " ".join(str(item.get("title", "")) + " " + str(item.get("objective", "")) + " " + str(item.get("source", ""))[:1500] for item in sources).lower()
    kinds = ["intuitive_explanation", "formal_definition"]
    if prerequisites:
        kinds.insert(0, "prerequisite_activation")
    if depth != "brief":
        kinds.insert(0, "learning_motivation")
    if re.search(r"matrix|graph|distribution|table|ماتریس|نمودار|جدول|توزیع", text):
        kinds.append("visual_explanation")
    if re.search(r"equation|formula|derivative|gradient|matrix|variance|معادله|فرمول|مشتق|گرادیان|ماتریس|واریانس", text):
        kinds.append("mathematical_explanation")
    kinds.append("worked_example")
    if depth == "deep":
        kinds.extend(["real_world_application", "common_misconceptions", "guided_practice"])
    kinds.extend(["understanding_check", "summary"])
    minutes = max(1, int(unit.get("estimated_minutes") or 1))
    return {"unit_id": unit["unit_id"], "language": language, "teaching_depth": depth,
            "estimated_minutes": minutes, "learning_objectives": list(unit.get("learning_objectives") or []),
            "components": [{"type": kind, "required": True,
                            "estimated_minutes": minutes // len(kinds) + (index < minutes % len(kinds))}
                           for index, kind in enumerate(kinds)]}


def _parse(raw):
    try:
        text = raw.strip() if isinstance(raw, str) else raw
        if isinstance(text, str):
            fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
            if fenced:
                text = fenced.group(1)
        result = json.loads(text)
    except (TypeError, ValueError):
        raise ValueError("The tutor returned invalid structured output; please retry.") from None
    if not isinstance(result, dict):
        raise ValueError("The tutor returned an invalid response; please retry.")
    return result


def question(section, source, language, complete):
    system = ("Interactive tutor prompt v1. Use only the supplied source and lesson section. "
              "Return JSON with question, expected_reasoning, misconceptions: [{id, description, indicators, remediation_strategy}]. "
              "Ask one conceptual application question without its answer. Misconception ids must be short snake_case. "
              "Write learner-facing text in " + ("natural Persian" if language == "fa" else "English") +
              "; retain LaTeX and English technical terms when useful. Do not invent citations.")
    data = _parse(complete(system, json.dumps({"section": section, "source": source}, ensure_ascii=False), 1200))
    if not all(isinstance(data.get(key), str) and data[key].strip() for key in ("question", "expected_reasoning")):
        raise ValueError("The tutor did not provide a valid question and reasoning.")
    misconceptions = []
    for item in data.get("misconceptions", []):
        if (isinstance(item, dict) and re.fullmatch(r"[a-z0-9_]{1,80}", str(item.get("id", "")))
                and all(isinstance(item.get(key), str) and item[key].strip() for key in ("description", "remediation_strategy"))
                and isinstance(item.get("indicators"), list) and all(isinstance(value, str) for value in item["indicators"])):
            misconceptions.append(item)
    return {"question": data["question"][:2000], "expected_reasoning": data["expected_reasoning"][:2000], "misconceptions": misconceptions[:8]}


def analyze(session, answer, source, complete, clarification=False):
    language = session["language"]
    system = ("Interactive diagnosis prompt v1. Use only supplied source and context. "
              "Accept mixed Persian-English terminology, equivalent mathematical notation, and spelling errors. "
              "Return JSON: {verdict: correct|partial|incorrect|uncertain, feedback:string, "
              "misconception_id:string|null, confidence:number, follow_up:string}. "
              "Only choose a supplied misconception ID when evidence supports it. Distinguish arithmetic errors. "
              "For uncertain or incorrect answers provide a short diagnostic question or progressive hint in follow_up; "
              "never reveal the complete answer. For clarification respond to the question without judging or revealing the answer. "
              "All learner-facing text must be in " + ("natural Persian" if language == "fa" else "English") + ".")
    data = _parse(complete(system, json.dumps({"question": session["question"], "current_follow_up": session.get("hint"), "answer": answer,
                                               "history": session["history"][-6:], "source": source,
                                               "clarification": clarification}, ensure_ascii=False), 1200))
    verdict = data.get("verdict")
    confidence = data.get("confidence")
    ids = {item["id"] for item in session["question"]["misconceptions"]}
    mid = data.get("misconception_id")
    if (verdict not in ("correct", "partial", "incorrect", "uncertain") or
            not isinstance(data.get("feedback"), str) or not data["feedback"].strip() or
            isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1 or
            (mid is not None and mid not in ids) or (verdict == "correct" and mid is not None) or
            (not clarification and verdict != "correct" and not str(data.get("follow_up") or "").strip())):
        raise ValueError("The tutor returned an inconsistent diagnosis; please retry.")
    return {"verdict": verdict, "feedback": data["feedback"][:2000], "misconception_id": mid,
            "confidence": confidence, "follow_up": str(data.get("follow_up") or "")[:2000]}


def record(session, answer, analysis, clarification=False):
    if session.get("status") != "waiting_for_answer":
        raise ValueError("This lesson is not waiting for an answer.")
    session["history"].append({"answer": answer, "analysis": analysis, "clarification": clarification})
    session["feedback"] = analysis["feedback"]
    if clarification:
        return
    mid = analysis["misconception_id"]
    if mid and analysis["confidence"] >= 0.7:
        key = session["question"]["atom_id"] + ":" + mid
        entry = session["diagnoses"].setdefault(key, {"id": mid, "atom_id": session["question"]["atom_id"], "occurrences": 0, "evidence": [], "remediation_attempts": 0, "correct_followups": 0, "status": "suspected"})
        entry["occurrences"] += 1
        entry["confidence"] = analysis["confidence"]
        entry["evidence"].append(answer)
        entry["remediation_attempts"] += 1
        entry["correct_followups"] = 0
        if entry["occurrences"] >= 2:
            entry["status"] = "active"
    if analysis["verdict"] == "correct" and analysis["confidence"] >= 0.7:
        for entry in session["diagnoses"].values():
            if entry["atom_id"] == session["question"]["atom_id"] and entry["status"] != "resolved":
                entry["correct_followups"] += 1
                if entry["correct_followups"] >= 2:
                    entry["status"] = "resolved"
        session["status"] = "ready_to_continue"
        session["hint"] = ""
    else:
        session["hint"] = analysis["follow_up"]
