import json
from types import SimpleNamespace

from pypdf import PdfWriter

from knowledge_graph.sources import pdf_text
from knowledge_graph.llm.client import call_llm
from knowledge_graph.llm.schemas import CourseObjective
from knowledge_graph.stages.stage_00_chunking import chunk_pdf
from knowledge_graph.stages.stage_01_syllabus.syllabus import parse_course_file
from knowledge_graph.stages.stage_01_syllabus.syllabus_extract import _slugify, filter_headings
from knowledge_graph.stages.stage_02_retrieval import vector_search
from knowledge_graph.stages.stage_03_decomposition.decompose import load_roots
from knowledge_graph.text import normalize_text


def test_persian_normalization_and_syllabus(tmp_path):
    assert normalize_text("  كتاب\u200cها  ") == normalize_text("کتاب ها")
    assert filter_headings(["فصل ۱: كتاب شبکه", "کتاب شبکه"]) == ["كتاب شبکه"]
    assert _slugify("شبکه های کامپیوتری") == "شبکه_های_کامپیوتری"
    course = tmp_path / "course.md"
    course.write_text("نام درس: شبکه\n" + "\n".join(f"فصل {number}: موضوع {number}" for number in range(1, 7)), encoding="utf-8")
    assert parse_course_file(course)["نام درس"] == "شبکه"
    assert len(load_roots(course)) == 6


def test_embedding_normalizes_persian_queries_and_documents(monkeypatch):
    monkeypatch.setattr(vector_search, "EMBEDDING_SOURCE", "local")
    monkeypatch.setattr(vector_search, "_local_embed_many", lambda texts: texts)
    assert vector_search.embed_many(["كتاب\u200cها", "کتاب ها"]) == ["کتاب ها", "کتاب ها"]


def test_persian_llm_instruction(monkeypatch):
    monkeypatch.setenv("GRAPH_OUTPUT_LANGUAGE", "fa")
    monkeypatch.setattr("knowledge_graph.llm.client.log_event", lambda **kwargs: None)
    def generate(messages, system):
        assert "Persian" in system
        return json.dumps({"objective": "آشنایی با مفاهیم شبکه های کامپیوتری"}, ensure_ascii=False), {}
    assert call_llm([], CourseObjective, generate=generate).objective == "آشنایی با مفاهیم شبکه های کامپیوتری"


def test_chunk_boundaries_preserve_persian(tmp_path, monkeypatch):
    path = tmp_path / "input.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(path)
    source = "شبکه های کامپیوتری و یادگیری فارسی " * 8
    monkeypatch.setattr(chunk_pdf, "extract_page", lambda *args, **kwargs: (source, {"quality_status": "ok"}))
    class ByteTokenizer:
        def encode(self, text):
            return list(text.encode("utf-8"))
        def decode_bytes(self, tokens):
            return bytes(tokens)
        def decode(self, tokens):
            return bytes(tokens).decode("utf-8")
    monkeypatch.setattr(chunk_pdf.tiktoken, "get_encoding", lambda name: ByteTokenizer())
    chunks = chunk_pdf.extract_chunks(path, chunk_size=7, overlap=2)
    assert len(chunks) > 1
    assert all("�" not in chunk["content"] and chunk["content"] in source for chunk in chunks)
    assert len({chunk["chunk_id"] for chunk in chunks}) == len(chunks)


def test_ocr_fallback_and_extracted_text(monkeypatch, tmp_path):
    monkeypatch.setenv("GRAPH_PDF_OCR", "auto")
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(stdout="متن فارسی".encode())
    monkeypatch.setattr(pdf_text.subprocess, "run", run)
    assert pdf_text.page_text(SimpleNamespace(extract_text=lambda: ""), tmp_path / "scan.pdf", 0) == "متن فارسی"
    ocr_calls = [command for command in calls if "--version" not in command]
    assert ocr_calls[0][0] == "pdftoppm" and ocr_calls[1][0] == "tesseract"
    assert pdf_text.page_text(SimpleNamespace(extract_text=lambda: "متن"), tmp_path / "text.pdf", 0) == "متن"
    assert len([command for command in calls if "--version" not in command]) == 2


def test_persian_presentation_forms_preserve_zwnj_and_line_breaks(monkeypatch, tmp_path):
    monkeypatch.setenv("GRAPH_PDF_OCR", "off")
    page = SimpleNamespace(extract_text=lambda: "ﻛﺘﺎﺏ\u200cها\nخط دوم")
    assert pdf_text.page_text(page, tmp_path / "text.pdf", 0) == "كتاب\u200cها\nخط دوم"


def test_auto_ocr_replaces_corrupt_text_and_retains_original_if_ocr_empty(monkeypatch, tmp_path):
    monkeypatch.setenv("GRAPH_PDF_OCR", "auto")
    page = SimpleNamespace(extract_text=lambda: "متن \ufffd\ufffd\ufffd خراب")
    monkeypatch.setattr(pdf_text.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout="متن درست".encode()))
    assert pdf_text.page_text(page, tmp_path / "bad.pdf", 0) == "متن درست"
    monkeypatch.setattr(pdf_text.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=b""))
    import pytest
    with pytest.warns(UserWarning, match="retaining"):
        assert pdf_text.page_text(page, tmp_path / "bad.pdf", 0) == "متن \ufffd\ufffd\ufffd خراب"


def test_chunking_preserves_page_line_breaks(tmp_path, monkeypatch):
    path = tmp_path / "input.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(path)
    monkeypatch.setattr(
        chunk_pdf, "extract_page",
        lambda *args, **kwargs: ("خط اول\n\nخط دوم", {"quality_status": "ok"}),
    )
    class ByteTokenizer:
        def encode(self, text):
            return list(text.encode("utf-8"))
        def decode(self, tokens):
            return bytes(tokens).decode("utf-8")
    monkeypatch.setattr(chunk_pdf.tiktoken, "get_encoding", lambda name: ByteTokenizer())
    chunks = chunk_pdf.extract_chunks(path)
    assert chunks[0]["content"] == "خط اول\n\nخط دوم"


def test_poppler_extractor_uses_selected_page(monkeypatch, tmp_path):
    monkeypatch.setenv("GRAPH_PDF_EXTRACTOR", "poppler")
    monkeypatch.setenv("GRAPH_PDF_OCR", "off")
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(stdout="متن فارسی\n".encode())
    monkeypatch.setattr(pdf_text.subprocess, "run", run)
    assert pdf_text.page_text(None, tmp_path / "book.pdf", 2) == "متن فارسی\n"
    assert commands[0][0:5] == ["pdftotext", "-f", "3", "-l", "3"]
