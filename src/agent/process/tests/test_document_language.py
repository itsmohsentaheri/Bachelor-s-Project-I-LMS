from types import SimpleNamespace
import io
import json

from knowledge_graph.sources import chunk_store
from knowledge_graph.language import detect_language, set_document_language, teaching_language_context
from process.stages.stage_01_placement import quiz


def test_detects_document_language_from_content():
    assert detect_language(["این کتاب درباره شبکه‌های کامپیوتری و پروتکل TCP است."]) == "fa"
    assert detect_language(["This book explains computer networks and TCP.", "مقدمه"]) == "en"
    assert detect_language(["123 !?"]) is None


def test_quiz_and_teaching_gateway_uses_document_language(monkeypatch):
    calls = []
    def create(**kwargs):
        calls.append(kwargs["messages"][0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(quiz, "_llm", lambda: (client, "model"))
    token = set_document_language("fa")
    try:
        quiz._complete("Teach this topic", "source")
        set_document_language("en")
        quiz._complete("Write a quiz", "source")
    finally:
        from knowledge_graph.language import _language
        _language.reset(token)
    assert "Persian" in calls[0]
    assert "English" in calls[1]


def test_teaching_language_overrides_document_in_gateway(monkeypatch):
    calls = []
    def create(**kwargs):
        calls.append(kwargs["messages"][0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(quiz, "_llm", lambda: (client, "model"))
    try:
        for document, selected in (("en", "fa"), ("fa", "en")):
            set_document_language(document)
            with teaching_language_context(selected):
                quiz._complete("Teach", "source")
        assert "Persian" in calls[0] and "English, regardless" not in calls[0]
        assert "English, regardless" in calls[1] and "Persian (فارسی)" not in calls[1]
    finally:
        set_document_language(None)


def test_reasoning_model_has_output_budget_without_changing_other_models(monkeypatch):
    calls = []
    def create(**kwargs):
        calls.append((kwargs["max_tokens"], kwargs.get("reasoning_effort")))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(quiz, "_llm", lambda: (client, "qwen3.8-flash"))
    quiz._complete("Teach", "source", 3200)
    quiz._complete("Teach", "source", 10000)
    monkeypatch.setattr(quiz, "_llm", lambda: (client, "another-model"))
    quiz._complete("Teach", "source", 1200)
    assert calls == [(8192, "low"), (10000, "low"), (1200, None)]


def test_stored_document_language_uses_chunk_content(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path))
    with chunk_store.ChunkWriter("persian", "Title") as writer:
        writer.add({"chunk_id": "chunk", "page_number": 1, "content": "آموزش شبکه های کامپیوتری", "token_count": 5})
    chunks = chunk_store.load_chunks("persian")
    assert detect_language(chunk["content"] for chunk in chunks) == "fa"


def test_agent_request_selects_language_from_document(monkeypatch, capsys):
    from tutor import agent_chat
    from knowledge_graph.language import document_language
    from process.stages.stage_02_adaptive_teaching import course

    document_id = "a" * 64
    monkeypatch.setattr(agent_chat, "authorize_document", lambda *args, **kwargs: {"title": "Course"})
    monkeypatch.setattr(chunk_store, "has_document", lambda source_id: True)
    monkeypatch.setattr(chunk_store, "load_chunks", lambda source_id: [{"content": "آموزش شبکه های کامپیوتری"}])
    monkeypatch.setattr(course, "read", lambda *args: {"language": document_language()})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"action": "roadmap", "document_id": document_id, "chat_id": "chat-12345"})))
    try:
        agent_chat.main()
        assert json.loads(capsys.readouterr().out)["language"] == "fa"
    finally:
        set_document_language(None)
