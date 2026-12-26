"""Run the real agent entry point with offline graph and model dependencies."""
import json
import os
from types import SimpleNamespace

from tutor import agent_chat
from knowledge_graph.sources import chunk_store
from process.stages.stage_01_placement import quiz
from process.stages.stage_02_adaptive_teaching import course


DOCUMENT = {"course": "Test", "mode": "linear", "version": 1,
            "topics": [{"node_id": "a1", "title": "Gradient", "learning_objective": "Explain gradient",
                        "topic": "Chapter 1", "chunk_ids": ["c1"], "estimated_time_min": 5}],
            "prerequisites": []}

agent_chat.authorize_document = lambda *args, **kwargs: {"title": "Test"}
chunk_store.has_document = lambda *_: True
chunk_store.load_chunks = lambda *_: [{"content": os.environ.get("LMS_TEST_SOURCE", "English textbook source") }]
course._load_graph = lambda *_: DOCUMENT
course._source = lambda *_: "[Page 1] " + os.environ.get("LMS_TEST_SOURCE", "English textbook source")
course._chapter_embeddings = lambda *_: None


def create(**kwargs):
    system = kwargs["messages"][0]["content"]
    user = json.loads(kwargs["messages"][1]["content"])
    with open(os.environ["LMS_LANGUAGE_TEST_LOG"], "a", encoding="utf-8") as output:
        output.write(json.dumps({"system": system, "user": user}, ensure_ascii=False) + "\n")
    if "Lesson coverage verifier" in system:
        result = {"assessments": [{"atom_id": item["atom_id"], "explains": True, "grounded": True}
                                  for item in user["atoms"]]}
    elif "curriculum analyst" in system:
        result = {}
    elif "Interactive tutor prompt" in system:
        result = {"question": "چرا؟", "expected_reasoning": "Because", "misconceptions": [
            {"id": "wrong_gradient", "description": "Incorrect gradient", "indicators": ["wrong"],
             "remediation_strategy": "compare"}]}
    elif "Interactive diagnosis prompt" in system:
        result = {"verdict": "incorrect", "feedback": "دوباره بررسی کنید", "confidence": 0.8,
                  "misconception_id": "wrong_gradient", "follow_up": "چرا؟"}
    elif "fair learning-assessment grader" in system:
        result = {"score": 100, "feedback": "پاسخ درست است."}
    else:
        atom_ids = [atom["node_id"] for atom in user["atoms"]]
        result = {"title": "Lesson", "sections": [{"title": "Section", "atom_ids": atom_ids,
                  "content": "Explanation", "formulas": [], "examples": [], "source_refs": ["Page 1"]}],
                  "covered_atom_ids": atom_ids, "sources": []}
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(result, ensure_ascii=False)))])


quiz._llm = lambda: (SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), "mock")

if __name__ == "__main__":
    try:
        agent_chat.main()
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error), "code": getattr(error, "code", None)}, ensure_ascii=False))
        raise SystemExit(1)
