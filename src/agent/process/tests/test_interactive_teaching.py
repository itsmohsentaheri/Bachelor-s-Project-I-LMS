import json

import pytest

from process.stages.stage_02_adaptive_teaching import interactive


def completion(data):
    return lambda system, user, limit: json.dumps(data, ensure_ascii=False)


def test_blueprints_reflect_concept_depth_and_budget():
    unit = {"unit_id": "u", "teaching_depth": "brief", "estimated_minutes": 5,
            "learning_objectives": ["Explain joins"]}
    brief = interactive.blueprint(unit, [{"title": "SQL join"}], [], "en")
    deep = interactive.blueprint({**unit, "teaching_depth": "deep", "estimated_minutes": 15},
                                 [{"title": "matrix gradient"}], [{"title": "derivative"}], "fa")
    assert sum(item["estimated_minutes"] for item in brief["components"]) == 5
    assert sum(item["estimated_minutes"] for item in deep["components"]) == 15
    assert deep["learning_objectives"] == unit["learning_objectives"]
    assert "mathematical_explanation" in [item["type"] for item in deep["components"]]
    assert "guided_practice" not in [item["type"] for item in brief["components"]]
    with pytest.raises(ValueError):
        interactive.blueprint(unit, [], [], "xx")


def test_uncertain_answers_stay_put_and_diagnosis_needs_repeated_evidence():
    session = {"status": "waiting_for_answer", "language": "fa", "history": [], "diagnoses": {},
               "question": {"atom_id": "a", "question": "چرا؟", "expected_reasoning": "reason",
                            "misconceptions": [{"id": "rows", "description": "rows", "indicators": [], "remediation_strategy": "compare"}]}}
    uncertain = {"verdict": "uncertain", "feedback": "بیشتر توضیح بدهید", "misconception_id": "rows", "confidence": 0.4, "follow_up": "ابعاد چیست؟"}
    interactive.record(session, "ردیف", interactive.analyze(session, "ردیف", "source", completion(uncertain)))
    assert session["status"] == "waiting_for_answer" and not session["diagnoses"]
    incorrect = {**uncertain, "verdict": "incorrect", "confidence": 0.9}
    for _ in range(2):
        interactive.record(session, "row", interactive.analyze(session, "row", "source", completion(incorrect)))
    assert session["diagnoses"]["a:rows"]["status"] == "active"
    correct = {"verdict": "correct", "feedback": "درست", "misconception_id": None, "confidence": 0.9, "follow_up": ""}
    interactive.record(session, "ستون column", interactive.analyze(session, "ستون column", "source", completion(correct)))
    assert session["status"] == "ready_to_continue"
    assert session["diagnoses"]["a:rows"]["status"] == "active"
    session["status"] = "waiting_for_answer"
    interactive.record(session, "ستون", interactive.analyze(session, "ستون", "source", completion(correct)))
    assert session["diagnoses"]["a:rows"]["status"] == "resolved"


@pytest.mark.parametrize("source,language", [("English source", "en"), ("English source", "fa"), ("متن فارسی", "en"), ("متن فارسی", "fa")])
def test_question_language_and_source_are_propagated(source, language):
    def model(system, user, limit):
        assert json.loads(user)["source"] == source
        assert ("natural Persian" in system) == (language == "fa")
        return json.dumps({"question": "Why $x^2$?", "expected_reasoning": "Because", "misconceptions": []})
    assert "$x^2$" in interactive.question({}, source, language, model)["question"]


def test_invalid_and_contradictory_outputs_fail_closed():
    with pytest.raises(ValueError):
        interactive.question({}, "source", "en", lambda *_: "not json")
    session = {"language": "en", "history": [], "question": {"misconceptions": []}}
    with pytest.raises(ValueError):
        interactive.analyze(session, "answer", "source", completion({"verdict": "correct", "feedback": "Yes", "misconception_id": "unknown", "confidence": 1}))


def test_fenced_json_question_and_diagnosis_are_validated():
    question = {"question": "چرا؟", "expected_reasoning": "دلیل", "misconceptions": []}
    model = lambda *args: "```json\n" + json.dumps(question, ensure_ascii=False) + "\n```"
    assert interactive.question({}, "source", "fa", model)["question"] == "چرا؟"
    session = {"language": "fa", "history": [], "question": {"misconceptions": []}}
    diagnosis = {"verdict": "correct", "feedback": "درست", "misconception_id": None, "confidence": 0.9, "follow_up": ""}
    model = lambda *args: "```json\n" + json.dumps(diagnosis, ensure_ascii=False) + "\n```"
    assert interactive.analyze(session, "پاسخ", "source", model)["verdict"] == "correct"
    with pytest.raises(ValueError):
        interactive.question({}, "source", "fa", lambda *args: "```json\n{}\n``` trailing")
