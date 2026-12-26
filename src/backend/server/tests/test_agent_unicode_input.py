import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("answer", [
    "گرادیان جهت بیشترین افزایش تابع است.",
    "این تابع پیوسته نیست؛ می‌توان آن را با مقدار ۱۲٫۵ بررسی کرد.",
    "پاسخ: f(x)=x²، در نقطهٔ x=۲؛ مثال 🌱",
])
def test_persian_answer_survives_legacy_windows_pipe_encoding(tmp_path, answer):
    root = Path(__file__).resolve().parents[4]
    fixture = Path(__file__).with_name("language_agent_fixture.py")
    agent = root / "src" / "agent"
    log_path = tmp_path / "prompts.jsonl"
    environment = {
        **os.environ,
        "BACHELOR_PROJECT_DIR": str(tmp_path),
        "LMS_TEST_SOURCE": "این متن فارسی دربارهٔ گرادیان و تابع است.",
        "LMS_LANGUAGE_TEST_LOG": str(log_path),
        "PYTHONPATH": os.pathsep.join([str(agent), str(agent / "gen_graph"), str(fixture.parent.parent)]),
        "PYTHONIOENCODING": "cp1252",
        "PYTHONUTF8": "0",
    }
    base = {"chat_id": "chat-12345", "document_id": "a" * 64}

    def request(**payload):
        result = subprocess.run(
            [sys.executable, str(fixture)],
            input=json.dumps({**base, **payload}, ensure_ascii=False).encode("utf-8"),
            capture_output=True, env=environment, check=True,
        )
        return json.loads(result.stdout.decode("utf-8").splitlines()[-1])

    plan = request(action="teaching_plan", chapter="Chapter 1")
    unit_id = plan["chapters"][0]["units"][0]["unit_id"]
    session = request(action="interactive_start", unit_id=unit_id, language="fa")["chapters"][0]["units"][0]["interactive"]
    assert session["question"] == "چرا؟"
    response = request(action="interactive_answer", unit_id=unit_id, answer=answer,
            session_id=session["session_id"], question_id=session["question_id"],
            revision=session["revision"], submission_id="persian-answer-1")
    assert response["chapters"][0]["units"][0]["interactive"]["feedback"] == "دوباره بررسی کنید"
    prompts = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    diagnosis = next(item for item in prompts if "Interactive diagnosis prompt" in item["system"])
    assert diagnosis["user"]["answer"] == answer

    state_path = tmp_path / ".agent_chats" / base["chat_id"] / "documents" / base["document_id"] / "course.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["teaching_units"][unit_id]["assessment"] = {
        "id": "written-test", "questions": [{"type": "explanatory", "question": "گرادیان چیست؟",
                                                   "expected_answer": answer}],
    }
    state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    result = request(action="unit_submit", unit_id=unit_id, test_id="written-test", answers=[answer])
    assert result["result"]["passed"]
    assert result["result"]["review"][0]["selected"] == answer
    assert result["result"]["review"][0]["question"] == "گرادیان چیست؟"
    assert result["result"]["review"][0]["explanation"] == "پاسخ درست است."
    prompts = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    grade = next(item for item in prompts if "fair learning-assessment grader" in item["system"])
    assert grade["user"]["learner_answer"] == answer
    assert grade["user"]["question"] == "گرادیان چیست؟"
