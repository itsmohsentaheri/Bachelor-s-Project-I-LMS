import json
import logging
from unittest.mock import patch

import pytest

from knowledge_graph.sources.atom_sources import build_source_passages
from process.stages.stage_01_placement import quiz as stage_01_quiz
from process.stages.stage_02_adaptive_teaching import course
from process.stages.stage_02_adaptive_teaching import teacher


DOC = "d" * 64


def embedded_topic(node_id="n1", title="Mahalanobis distance", pages=(85, 86)):
    chunks = [
        {"chunk_id": f"{DOC[:16]}_p{page}_c1", "page_number": page,
         "content": f"Mahalanobis distance explanation on page {page}.",
         "provenance": "document"}
        for page in pages
    ]
    passages = build_source_passages(chunks, DOC)
    return {
        "node_id": node_id,
        "title": title,
        "learning_objective": "The learner can explain Mahalanobis distance.",
        "chunk_ids": [p["chunk_id"] for p in passages],
        "source_passages": passages,
        "source_coverage": "verified",
    }


def test_teaching_source_uses_embedded_passages_without_chunk_store():
    topic = embedded_topic()
    with patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")), \
         patch.object(course, "_search_chunks", side_effect=AssertionError("chunk store used")):
        source = course._source(DOC, topic)
    assert "[Page 85] Mahalanobis distance explanation on page 85." in source
    assert "[Page 86] Mahalanobis distance explanation on page 86." in source


def test_citations_use_original_page_numbers():
    topic = embedded_topic()
    source = course._source(DOC, topic)
    assert teacher.pages_from_source(source) == ["85", "86"]


def test_unit_sources_uses_embedded_passages():
    topic = embedded_topic()
    graph = {"document_id": DOC, "topics": [topic]}
    with patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")), \
         patch.object(course, "_search_chunks", side_effect=AssertionError("chunk store used")):
        sources = course._unit_sources(DOC, graph, {"atom_ids": [topic["node_id"]]})
    assert len(sources) == 1
    assert "Mahalanobis distance explanation on page 85." in sources[0]["source"]
    assert sources[0]["pages"] == ["85", "86"]


def test_missing_embedded_sources_produce_explicit_diagnostic(caplog):
    topic = {
        "node_id": "n1",
        "title": "Mahalanobis distance",
        "chunk_ids": [],
        "source_passages": [],
        "source_coverage": "insufficient",
    }
    with caplog.at_level(logging.WARNING, logger=course.__name__), \
         patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")), \
         patch.object(course, "_search_chunks", side_effect=AssertionError("chunk store used")):
        assert course._source(DOC, topic) == ""
    assert any("no valid document passages" in record.message for record in caplog.records)


def test_legacy_atom_uses_compatibility_path():
    legacy = {"node_id": "n1", "title": "Variance", "chunk_ids": ["ref"]}
    chunk = {"chunk_id": "ref", "provenance": "document", "page": 3,
             "text": "Variance measures spread."}
    with patch.object(course, "_fetch_chunks", return_value=[chunk]) as fetch, \
         patch.object(course, "_search_chunks") as search:
        assert course._source(DOC, legacy) == "[Page 3] Variance measures spread."
    fetch.assert_called_once()
    search.assert_not_called()


def test_onboarding_excerpts_prefer_embedded_sources():
    topic = embedded_topic()
    graph = {"document_id": DOC, "topics": [topic]}
    with patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")):
        excerpts = course._onboarding_excerpts(graph)
    assert [excerpt["page"] for excerpt in excerpts] == ["85", "86"]


def test_degraded_extraction_is_surfaced_in_runtime_source(caplog):
    topic = embedded_topic()
    topic["source_passages"][0]["extraction_metadata"] = {"quality_status": "degraded"}
    with caplog.at_level(logging.WARNING, logger=course.__name__):
        source = course._source(DOC, topic)
    assert "[Page 85]" in source
    assert any("degraded extraction quality" in record.message for record in caplog.records)


def test_quiz_generation_uses_embedded_sources(tmp_path, monkeypatch):
    from tutor import agent_tools

    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    topic = embedded_topic()
    course_payload = {
        "course": "Pattern Recognition",
        "atoms": [topic],
        "learning_scope": None,
        "ready_for_final": False,
    }
    captured: dict[str, str] = {}

    def fake_build_questions(source, book_text, complete, count, topic_title):
        captured["source"] = source
        return [{
            "type": "multiple_choice",
            "origin": "book",
            "question": "Which distance uses the covariance matrix?",
            "options": {"A": "Mahalanobis", "B": "Hamming", "C": "Manhattan", "D": "Jaccard"},
            "answer": "A",
            "topic": topic_title,
            "explanation": "Mahalanobis distance uses covariance.",
        }]

    with patch.object(course, "read", return_value=course_payload), \
         patch.object(agent_tools, "_load_graph", return_value={"topics": [topic]}), \
         patch.object(stage_01_quiz.book_questions, "build_questions", side_effect=fake_build_questions), \
         patch.object(stage_01_quiz.chunk_store, "fetch", side_effect=AssertionError("chunk store used")), \
         patch.object(stage_01_quiz.chunk_store, "document_text", side_effect=AssertionError("chunk store used")):
        result = stage_01_quiz.generate(DOC, "chat-12345")
    assert captured["source"]
    assert "[Page 85]" in captured["source"]
    assert "Mahalanobis distance explanation on page 85." in captured["source"]
    assert result["questions"]


def test_agent_read_db_falls_back_to_embedded_sources(monkeypatch):
    from tutor import agent_tools

    topic = embedded_topic()
    monkeypatch.setattr(agent_tools, "_load_graph", lambda document_id: {"topics": [topic]})
    monkeypatch.setattr(agent_tools, "_fetch_chunks", lambda document_id, ids: [])
    monkeypatch.setattr(agent_tools, "_search_chunks", lambda document_id, query, limit=5: [])
    monkeypatch.setattr(agent_tools, "authorize_document", lambda *args, **kwargs: {"document_id": DOC})
    monkeypatch.setattr(agent_tools, "allowed_tools", lambda: {"read_db"})

    by_id = agent_tools.dispatch_tool("read_db", {"chunk_ids": [topic["chunk_ids"][0]]}, DOC)
    assert by_id and by_id[0]["page"] == 85

    by_query = agent_tools.dispatch_tool("read_db", {"query": "Mahalanobis distance"}, DOC)
    assert by_query and by_query[0]["provenance"] == "document"


def test_semantically_verified_topic_uses_embedded_sources_without_chunk_store():
    topic = embedded_topic()
    topic["source_coverage"] = "semantically_verified"
    with patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")), \
         patch.object(course, "_search_chunks", side_effect=AssertionError("chunk store used")):
        source = course._source(DOC, topic)
    assert "[Page 85] Mahalanobis distance explanation on page 85." in source
    assert "[Page 86] Mahalanobis distance explanation on page 86." in source


def test_semantically_verified_without_passages_does_not_fall_back(caplog):
    topic = {
        "node_id": "n1",
        "title": "Mahalanobis distance",
        "source_passages": [],
        "source_coverage": "semantically_verified",
    }
    with caplog.at_level(logging.WARNING, logger=course.__name__), \
         patch.object(course, "_fetch_chunks", side_effect=AssertionError("chunk store used")), \
         patch.object(course, "_search_chunks", side_effect=AssertionError("chunk store used")):
        assert course._source(DOC, topic) == ""
    assert any("no valid document passages" in record.message for record in caplog.records)
