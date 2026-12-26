import hashlib
import json
from pathlib import Path

import pytest

from knowledge_graph.sources import chunk_store, pdf_text
from knowledge_graph.sources.atom_sources import build_source_passage, extraction_metadata
from knowledge_graph.stages.stage_00_chunking import chunk_pdf


PERSIAN_DOC_ID = "7c8ce74fa0d62eaf58c3e5e854720fcb110996820e30a156155e0f7e57afe74b"
PERSIAN_PAGES = (78, 85, 86, 90, 96)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[5]


def _persian_pdf() -> Path | None:
    jobs = _project_root() / ".graph_jobs"
    for candidate in sorted(jobs.glob("*/upload.pdf")):
        try:
            if chunk_pdf.document_id(candidate) == PERSIAN_DOC_ID:
                return candidate
        except OSError:
            continue
    return None


def _latin_pdf(tmp_path: Path, lines: list[str]) -> Path:
    from reportlab.pdfgen import canvas

    pdf = tmp_path / "latin.pdf"
    writer = canvas.Canvas(str(pdf))
    for line in lines:
        writer.drawString(72, 720, line)
        writer.showPage()
    writer.save()
    return pdf


class _ByteTokenizer:
    def encode(self, text):
        return list(text.encode("utf-8"))

    def decode_bytes(self, tokens):
        return bytes(tokens)

    def decode(self, tokens):
        return bytes(tokens).decode("utf-8")


# ----------------------------- extraction stage -----------------------------

def test_latin_pdf_extracts_clean_ok(tmp_path):
    from pypdf import PdfReader

    pdf = _latin_pdf(tmp_path, ["Euclidean distance y = (x - mu)^T (x - mu)"])
    reader = PdfReader(str(pdf))
    text, metadata = pdf_text.extract_page(reader.pages[0], pdf, 0, reader=reader)
    assert "Euclidean distance" in text
    assert metadata["quality_status"] == "ok"
    assert metadata["unmapped_glyph_ratio"] == 0.0
    assert metadata["text_origin"] == "native"
    assert metadata["native_text_available"] is True


def test_persian_pdf_incomplete_tounicode_is_degraded():
    pdf = _persian_pdf()
    if pdf is None:
        pytest.skip("investigated Persian PDF is not present")
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    for page_number in PERSIAN_PAGES:
        _, metadata = pdf_text.extract_page(reader.pages[page_number - 1], pdf, page_number - 1, reader=reader)
        # Incomplete ToUnicode mappings must be detected even though the text
        # has no replacement characters.
        assert metadata["unmapped_glyph_ratio"] is not None
        assert metadata["unmapped_glyph_ratio"] > 0
        assert metadata["quality_status"] == "degraded"
        assert metadata["extractor"] == "pypdf"
        assert metadata["extractor_version"]


def test_persian_pdf_raw_metrics_for_investigated_pages():
    """Regression expectations for Ehsan-revised-Pattern-Book.pdf (pypdf).

    These counts are the *raw* measurements for this exact document and must be
    re-audited if the extractor changes. They are test expectations only; the
    production code never hardcodes page numbers.
    """
    pdf = _persian_pdf()
    if pdf is None:
        pytest.skip("investigated Persian PDF is not present")
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    expected = {
        78: {"total": 399, "unmapped": 9, "type0_total": 357, "type0_unmapped": 9},
        85: {"total": 1096, "unmapped": 35, "type0_total": 1007, "type0_unmapped": 35},
        86: {"total": 963, "unmapped": 25, "type0_total": 720, "type0_unmapped": 25},
        90: {"total": 1097, "unmapped": 35, "type0_total": 1059, "type0_unmapped": 35},
        96: {"total": 968, "unmapped": 17, "type0_total": 928, "type0_unmapped": 17},
    }
    for page_number, counts in expected.items():
        _, metadata = pdf_text.extract_page(
            reader.pages[page_number - 1], pdf, page_number - 1, reader=reader
        )
        assert metadata["total_glyphs"] == counts["total"]
        assert metadata["unmapped_glyphs"] == counts["unmapped"]
        assert metadata["type0_total_glyphs"] == counts["type0_total"]
        assert metadata["type0_unmapped_glyphs"] == counts["type0_unmapped"]
        # Presentation forms are measured on the original extraction, not after
        # normalisation (which would report ~0).
        assert metadata["presentation_form_ratio"] > 0.4
        assert metadata["normalized_presentation_form_ratio"] == 0.0
        assert metadata["nul_char_ratio"] > 0
        assert metadata["quality_status"] == "degraded"


def test_presentation_forms_are_measured_before_normalization():
    raw = "\ufb50\ufb51\ufb52\ufb53\ufb54\ufb55 abc"
    normalized = pdf_text._normalize_presentation_forms(raw)
    assert "\ufb50" not in normalized
    metadata = extraction_metadata(normalized, unmapped_glyph_ratio=0.0, raw_text=raw)
    assert metadata["presentation_form_ratio"] > 0.5
    assert metadata["normalized_presentation_form_ratio"] == 0.0
    # Presentation forms are valid Unicode, not corruption.
    assert metadata["quality_status"] == "ok"


def test_extract_page_keeps_normalized_text_but_measures_original(tmp_path, monkeypatch):
    monkeypatch.setenv("GRAPH_PDF_EXTRACTOR", "pypdf")
    monkeypatch.setenv("GRAPH_PDF_OCR", "off")

    class _FakePage:
        def extract_text(self):
            return "\ufb50\ufb51\ufb52\ufb53\ufb54\ufb55 abc"

    text, metadata = pdf_text.extract_page(_FakePage(), tmp_path / "x.pdf", 0, reader=None)
    assert "\ufb50" not in text
    assert metadata["presentation_form_ratio"] > 0.5
    assert metadata["normalized_presentation_form_ratio"] == 0.0


def test_nul_characters_are_measured_separately_from_invalid_characters():
    text = "abc\x00def\x00ghi\x00jkl"
    metadata = extraction_metadata(text, unmapped_glyph_ratio=0.0)
    assert metadata["nul_char_ratio"] > 0
    assert metadata["invalid_char_ratio"] == 0.0
    # NULs still flag degraded quality even when the invalid-char ratio is 0.
    assert metadata["quality_status"] == "degraded"


def test_type0_ratio_is_not_diluted_by_simple_font_glyphs():
    coverage = {
        "total_glyphs": 1000, "unmapped_glyphs": 5, "unmapped_glyph_ratio": 0.005,
        "type0_total_glyphs": 50, "type0_unmapped_glyphs": 5,
        "type0_unmapped_glyph_ratio": 0.10,
        "simple_total_glyphs": 950, "simple_unmapped_glyphs": 0,
        "simple_unmapped_glyph_ratio": 0.0,
    }
    metadata = extraction_metadata("clean enough text", coverage=coverage)
    assert metadata["unmapped_glyph_ratio"] == 0.005
    assert metadata["type0_unmapped_glyph_ratio"] == 0.1
    assert metadata["quality_status"] == "degraded"


def test_aggregate_ratio_is_used_when_no_type0_glyphs():
    coverage = {
        "total_glyphs": 100, "unmapped_glyphs": 5, "unmapped_glyph_ratio": 0.05,
        "type0_total_glyphs": 0, "type0_unmapped_glyphs": 0,
        "type0_unmapped_glyph_ratio": None,
    }
    metadata = extraction_metadata("clean enough text", coverage=coverage)
    assert metadata["quality_status"] == "degraded"


def test_valid_persian_text_is_not_falsely_rejected():
    clean = "فاصله‌ی ماهالونبیس با ماتریس کوواریانس محاسبه می‌شود."
    metadata = extraction_metadata(clean, unmapped_glyph_ratio=0.0)
    assert metadata["quality_status"] == "ok"
    assert metadata["invalid_char_ratio"] == 0.0


def test_mathematical_formula_is_preserved(tmp_path):
    from pypdf import PdfReader

    formula = "y = (x - mu)^T Sigma^-1 (x - mu)"
    pdf = _latin_pdf(tmp_path, [formula])
    reader = PdfReader(str(pdf))
    text, _ = pdf_text.extract_page(reader.pages[0], pdf, 0, reader=reader)
    assert "Sigma^-1" in text
    assert "(x - mu)" in text


def test_extraction_metadata_propagates_page_to_chunk_to_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path / "chunks"))
    monkeypatch.delenv("CHUNK_ARCHIVE_DIR", raising=False)
    monkeypatch.setattr(chunk_pdf.tiktoken, "get_encoding", lambda name: _ByteTokenizer())
    chunk_store.clear_cache()
    pdf = _latin_pdf(tmp_path, ["Mahalanobis distance uses the covariance matrix."])

    chunks = chunk_pdf.extract_chunks(pdf)
    assert chunks and chunks[0]["extraction_metadata"]["quality_status"] == "ok"
    assert chunks[0]["page_index"] == 1

    doc_id = chunk_pdf.document_id(pdf)
    chunk_store.save_chunks(doc_id, chunks, source_title="Latin")
    chunk_store.clear_cache()
    rows = chunk_store.load_chunks(doc_id)
    assert rows[0]["extraction_metadata"]["quality_status"] == "ok"
    assert rows[0]["page_index"] == 1

    passage = build_source_passage(
        {**rows[0], "text": rows[0]["content"]}, doc_id,
    )
    assert passage["extraction_metadata"]["quality_status"] == "ok"
    assert passage["page_index"] == 1
    assert passage["printed_page_number"] is None
    chunk_store.clear_cache()


def test_unknown_extraction_metadata_when_pdf_signal_unavailable(tmp_path, monkeypatch):
    # Text-only fallback (no PDF ToUnicode signal) must be "unknown", not "ok".
    assert extraction_metadata("clean looking text")["quality_status"] == "unknown"
    # A legacy chunk with no persisted extraction metadata yields "unknown" too.
    passage = build_source_passage(
        {"chunk_id": "doc_p5_c1", "page_number": 5, "content": "clean looking text",
         "provenance": "document"},
        "doc",
    )
    assert passage["extraction_metadata"]["quality_status"] == "unknown"


def test_ocr_provenance_is_recorded(tmp_path, monkeypatch):
    from pypdf import PdfReader

    pdf = _latin_pdf(tmp_path, ["native text"])
    reader = PdfReader(str(pdf))
    monkeypatch.setenv("GRAPH_PDF_OCR", "always")
    monkeypatch.setenv("GRAPH_OCR_LANG", "fas+eng")
    monkeypatch.setattr(
        pdf_text, "_ocr_page",
        lambda path, index: ("متن استخراج شده با OCR", {
            "engine": "tesseract", "version": "tesseract 5.x",
            "lang": "fas+eng", "dpi": 300, "renderer": "pdftoppm",
        }),
    )
    text, metadata = pdf_text.extract_page(reader.pages[0], pdf, 0, reader=reader)
    assert "OCR" in text
    assert metadata["text_origin"] == "ocr"
    assert metadata["native_text_available"] is False
    assert metadata["ocr"]["engine"] == "tesseract"
    assert metadata["ocr"]["lang"] == "fas+eng"
    assert metadata["ocr"]["version"] == "tesseract 5.x"


def test_ocr_failure_in_auto_mode_retains_native_text(tmp_path, monkeypatch):
    from pypdf import PdfReader

    pdf = _latin_pdf(tmp_path, ["native text stays"])
    reader = PdfReader(str(pdf))
    monkeypatch.setenv("GRAPH_PDF_OCR", "auto")
    # Force the native page to look degraded so auto mode attempts OCR.
    monkeypatch.setattr(pdf_text, "_glyph_coverage", lambda page, reader: {"unmapped_glyph_ratio": 0.5})
    monkeypatch.setattr(
        pdf_text, "_ocr_page",
        lambda path, index: (_ for _ in ()).throw(RuntimeError("tesseract missing")),
    )
    text, metadata = pdf_text.extract_page(reader.pages[0], pdf, 0, reader=reader)
    assert "native text stays" in text
    assert metadata["text_origin"] == "native"
    assert metadata["ocr"] is None


def test_printed_page_number_detection():
    assert pdf_text.detect_printed_page_number("12\nbody text") == 12
    assert pdf_text.detect_printed_page_number("body text\n۷") == 7
    # Running headers with text around the number are not treated as page numbers.
    assert pdf_text.detect_printed_page_number("69 QDA and LDA methods") is None
    assert pdf_text.detect_printed_page_number("") is None


def test_chunk_store_backward_compatible_without_new_columns(tmp_path, monkeypatch):
    monkeypatch.setenv("CHUNK_STORE_DIR", str(tmp_path / "chunks"))
    monkeypatch.delenv("CHUNK_ARCHIVE_DIR", raising=False)
    chunk_store.clear_cache()
    # Write an old-style CSV that predates the extraction columns.
    path = chunk_store.chunk_path("legacy")
    path.parent.mkdir(parents=True, exist_ok=True)
    old_fields = ["chunk_id", "source_id", "source_title", "page_number", "content",
                  "token_count", "embedding", "provenance"]
    import csv
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=old_fields)
        writer.writeheader()
        writer.writerow({
            "chunk_id": "legacy_p3_c1", "source_id": "legacy", "source_title": "Old",
            "page_number": 3, "content": "old chunk", "token_count": 2,
            "embedding": "", "provenance": "document",
        })
    chunk_store.clear_cache()
    rows = chunk_store.load_chunks("legacy")
    assert rows[0]["content"] == "old chunk"
    assert rows[0]["extraction_metadata"] is None
    assert rows[0]["page_index"] is None
    chunk_store.clear_cache()
