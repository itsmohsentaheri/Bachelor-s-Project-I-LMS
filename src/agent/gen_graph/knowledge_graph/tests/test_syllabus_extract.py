"""Tests for syllabus_extract.py — phase -1: PDF -> course .md.

All LLM interaction goes through injected fake ``generate`` functions (the same
mock seam call_llm already exposes), so no network is needed. PDF fixtures are
synthesized with reportlab + pypdf.

Run from the project root:
    pytest src/agent/gen_graph/knowledge_graph/tests/test_syllabus_extract.py -v
"""
import json
import re
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from knowledge_graph.stages.stage_01_syllabus import syllabus_extract as sx
from knowledge_graph.stages.stage_01_syllabus.syllabus import parse_course_file
from knowledge_graph.stages.stage_01_syllabus.syllabus_extract import (
    extract_syllabus,
    filter_headings,
    find_toc_pages,
    notes_headings,
    outline_headings,
    parse_toc_lines,
    write_course_md,
)


# ----------------------------- fake LLM -----------------------------

ROOTS = [
    "Signals and Systems Basics", "Convolution and LTI Systems", "Fourier Series",
    "Fourier Transform", "Sampling Theorem", "Laplace Transform", "Z Transform",
]
ROOTS_JSON = json.dumps({"roots": ROOTS})
TOC_JSON = json.dumps({"chapters": [
    {"number": i + 1, "title": t}
    for i, t in enumerate(ROOTS)
]})
EXCERPT_JSON = json.dumps({"headings": ["Signals", "Convolution", "Sampling"]})
OBJECTIVE = "Prepare computer engineering students to analyse signals and systems."
OBJECTIVE_JSON = json.dumps({"objective": OBJECTIVE})


def roots_generate(messages, system):
    if system is sx.RELEVANCE_SYSTEM:
        return selection_response(messages)
    if system is sx.OBJECTIVE_SYSTEM:
        return OBJECTIVE_JSON, {"input_tokens": 100, "output_tokens": 30}
    return ROOTS_JSON, {"input_tokens": 100, "output_tokens": 50}


def dispatch_generate(messages, system):
    """Answer whatever schema the current stage asks for."""
    if system is sx.RELEVANCE_SYSTEM:
        return selection_response(messages)
    if system is sx.OBJECTIVE_SYSTEM:
        return OBJECTIVE_JSON, {"input_tokens": 100, "output_tokens": 30}
    if system is sx.EXCERPT_SYSTEM:
        return EXCERPT_JSON, {"input_tokens": 100, "output_tokens": 20}
    return ROOTS_JSON, {"input_tokens": 100, "output_tokens": 50}


def exploding_generate(messages, system):
    if system is sx.RELEVANCE_SYSTEM:
        return selection_response(messages)
    raise AssertionError("the LLM must not be called on this path")


def selection_response(messages):
    indices = [int(value) for value in re.findall(r"^(\d+)\. ", messages[0]["content"], re.M)]
    return json.dumps({"indices": indices}), {}


# ----------------------------- PDF fixtures -----------------------------

def write_text_pdf(pages: list[str], path: Path) -> Path:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    for text in pages:
        y = 800
        for line in text.splitlines():
            c.drawString(72, y, line)
            y -= 18
        c.showPage()
    c.save()
    return path


def add_outline(pdf: Path, titles: list[str]) -> Path:
    """Copy the PDF and attach one top-level bookmark per title."""
    reader = PdfReader(str(pdf))
    writer = PdfWriter(clone_from=str(pdf))
    for i, t in enumerate(titles):
        writer.add_outline_item(t, min(i, len(reader.pages) - 1))
    out = pdf.with_suffix(".outlined.pdf")
    with open(out, "wb") as fh:
        writer.write(fh)
    return out


TOC_PAGE = "\n".join(
    ["Contents", ""]
    + [f"{i}  {t} .......... {20 + i}" for i, t in enumerate(ROOTS, 1)]
)

NOTES_PAGES = [
    "Lecture 1: Signals\n\n"
    "A signal is a function of time. We classify signals as continuous or discrete.",
    "Lecture 2: Convolution\n\n"
    "The convolution integral defines the output of an LTI system given its impulse response.",
    "Lecture 3: Fourier Series\n\n"
    "Periodic signals decompose into sums of complex exponentials.",
    "Lecture 4: Fourier Transform\n\n"
    "The Fourier transform extends the series to aperiodic signals.",
    "Lecture 5: Sampling\n\n"
    "The sampling theorem states the conditions for perfect reconstruction.",
    "Lecture 6: Laplace Transform\n\n"
    "The Laplace transform generalizes the Fourier transform to the complex plane.",
]


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Never touch the repo's real courses/cache directory from tests."""
    monkeypatch.setattr(sx, "CACHE_DIR", tmp_path / "cache")


# ----------------------------- unit: TOC parsing -----------------------------

def test_parse_toc_lines_dot_leaders():
    text = "\n".join(
        [f"{i} {t} .......... {20 + i}" for i, t in enumerate(ROOTS, 1)]
    )
    assert parse_toc_lines(text) == ROOTS


def test_parse_toc_lines_spaced_gap():
    text = "\n".join([f"{i} {t}  {20 + i}" for i, t in enumerate(ROOTS, 1)])
    assert parse_toc_lines(text) == ROOTS


def test_parse_toc_lines_ignores_subsections():
    text = "\n".join([
        "1 Signals and Systems Basics ..... 21",
        "1.1 Continuous and Discrete Signals ..... 22",
        "1.2 Signal Energy and Power ..... 25",
        "2 Convolution and LTI Systems ..... 40",
    ])
    assert parse_toc_lines(text) == ["Signals and Systems Basics", "Convolution and LTI Systems"]


def test_filter_headings_drops_front_matter_and_dedupes():
    raw = [
        "Preface", "Chapter 1: Signals", "signals", "Index",
        "1. Signals and Systems Basics", "Appendix A",
        "Signals and Systems Basics",
    ]
    assert filter_headings(raw) == ["Signals", "Signals and Systems Basics"]


def test_filter_headings_excludes_bilingual_back_matter_without_dropping_topics():
    headings = ["Appendix A: Additional Material", "Acknowledgements to Professors",
                "پیوست الف: مطالب تکمیلی", "سپاس‌گزاری از استادان",
                "Memory References", "پردازش پیوسته سیگنال"]
    assert filter_headings(headings) == ["Memory References", "پردازش پیوسته سیگنال"]


def test_select_relevant_headings_uses_course_and_preserves_order(tmp_path):
    doc = tmp_path / "book.pdf"
    doc.write_bytes(b"fixture")
    headings = ["Signals", "A Tribute to Our Professors", "Sampling", "Network Administration"]
    def select(messages, system):
        assert system is sx.RELEVANCE_SYSTEM
        assert "Course: Signals" in messages[0]["content"]
        return json.dumps({"indices": [3, 1]}), {}
    assert sx.select_relevant_headings(headings, doc, "Signals", select) == ["Signals", "Sampling"]


def test_select_relevant_headings_rejects_invalid_indices(tmp_path):
    doc = tmp_path / "book.pdf"
    doc.write_bytes(b"fixture")
    def invalid(messages, system):
        return json.dumps({"indices": [1, 9]}), {}
    with pytest.raises(ValueError, match="invalid heading indices"):
        sx.select_relevant_headings(["Signals", "Sampling"], doc, "Signals", invalid)


def test_extraction_excludes_irrelevant_bookmarks(tmp_path):
    headings = ROOTS + ["Appendix A: Formulas", "A Tribute to Our Professors"]
    pdf = add_outline(write_text_pdf(["chapter page"] * len(headings), tmp_path / "book.pdf"), headings)
    def select(messages, system):
        assert "Appendix" not in messages[0]["content"]
        return json.dumps({"indices": list(range(1, len(ROOTS) + 1))}), {}
    out = tmp_path / "course.md"
    extract_syllabus(pdf, "textbook", "Signals", objective="Signals", generate=select, out_path=out)
    assert list(parse_course_file(out)["chapters"].values()) == ROOTS + ["Appendix A: Formulas"]


# ----------------------------- textbook ladder -----------------------------

def test_outline_extraction_from_bookmarks(tmp_path):
    pdf = add_outline(
        write_text_pdf(["chapter page"] * 8, tmp_path / "book.pdf"),
        [f"{t}" for t in ROOTS],
    )
    reader = PdfReader(str(pdf))
    assert outline_headings(reader) == ROOTS


def test_textbook_printed_toc_no_llm_needed(tmp_path):
    pdf = write_text_pdf(
        ["Signals and Systems\nJ. Doe\nPress", TOC_PAGE, "body page"] * 1,
        tmp_path / "printed_toc.pdf",
    )
    reader = PdfReader(str(pdf))
    assert find_toc_pages(reader) == [1]

    out = tmp_path / "signals.md"
    extract_syllabus(
        pdf, kind="textbook", course_name="Signals and Systems",
        objective="For electrical engineering undergraduates.",
        generate=exploding_generate, out_path=out,
    )
    parsed = parse_course_file(out)
    assert list(parsed["chapters"].values()) == ROOTS
    assert parsed["course name"] == "Signals and Systems"
    assert parsed["course objective"] == "For electrical engineering undergraduates."


def test_textbook_llm_fallback(tmp_path):
    noisy_toc = "\n".join(["Contents"] + [f"{i} {t} {20 + i}" for i, t in enumerate(ROOTS, 1)])
    pdf = write_text_pdf(["cover", noisy_toc], tmp_path / "noisy.pdf")

    def toc_generate(messages, system):
        if system is sx.RELEVANCE_SYSTEM:
            return selection_response(messages)
        if system is sx.OBJECTIVE_SYSTEM:
            return OBJECTIVE_JSON, {"input_tokens": 100, "output_tokens": 30}
        return TOC_JSON, {"input_tokens": 100, "output_tokens": 50}

    out = tmp_path / "noisy.md"
    extract_syllabus(
        pdf, kind="textbook", course_name="Noisy Book",
        generate=toc_generate, out_path=out,
    )
    assert list(parse_course_file(out)["chapters"].values()) == ROOTS


def test_textbook_consolidates_when_too_many_chapters(tmp_path):
    many = [f"Topic Family {i}" for i in range(1, 13)]        # 12 chapters
    pdf = add_outline(write_text_pdf(["x"] * 12, tmp_path / "big.pdf"), many)

    out = tmp_path / "big.md"
    extract_syllabus(
        pdf, kind="textbook", course_name="Big Book",
        generate=roots_generate, out_path=out,
    )
    chapters = parse_course_file(out)["chapters"]
    assert 6 <= len(chapters) <= 10
    assert list(chapters.values()) == ROOTS


def test_textbook_without_toc_raises(tmp_path):
    pdf = write_text_pdf(["only body text", "more body text"], tmp_path / "plain.pdf")
    with pytest.raises(ValueError, match="table of contents"):
        extract_syllabus(
            pdf, kind="textbook", course_name="Plain",
            generate=roots_generate, out_path=tmp_path / "plain.md",
        )


# ----------------------------- lecture notes -----------------------------

def test_notes_single_batch(tmp_path):
    pdf = write_text_pdf(NOTES_PAGES, tmp_path / "notes.pdf")

    out = tmp_path / "notes.md"
    extract_syllabus(
        pdf, kind="lecture_notes", course_name="Signals Course",
        generate=roots_generate, out_path=out,
    )
    parsed = parse_course_file(out)
    assert list(parsed["chapters"].values()) == ROOTS
    assert parsed["course name"] == "Signals Course"


def test_notes_filter_irrelevant_roots_before_writing(tmp_path):
    pdf = write_text_pdf(NOTES_PAGES, tmp_path / "notes.pdf")
    def generate(messages, system):
        if system is sx.RELEVANCE_SYSTEM:
            assert "Tribute to Professors" in messages[0]["content"]
            return json.dumps({"indices": list(range(1, 7))}), {}
        return json.dumps({"roots": ROOTS[:6] + ["Tribute to Professors"]}), {}
    out = tmp_path / "notes.md"
    extract_syllabus(pdf, "lecture_notes", "Signals", objective="Signals", generate=generate, out_path=out)
    assert list(parse_course_file(out)["chapters"].values()) == ROOTS[:6]


def test_extraction_accepts_fewer_than_six_relevant_topics(tmp_path):
    pdf = add_outline(write_text_pdf(["chapter"] * len(ROOTS), tmp_path / "book.pdf"), ROOTS)
    def select(messages, system):
        return json.dumps({"indices": [1, 2, 3]}), {}
    out = tmp_path / "course.md"
    extract_syllabus(pdf, "textbook", "Signals", objective="Signals", generate=select, out_path=out)
    assert list(parse_course_file(out)["chapters"].values()) == ROOTS[:3]


def test_short_book_groups_appendices_and_loads_roots(tmp_path):
    from knowledge_graph.stages.stage_03_decomposition.decompose import load_roots
    headings = ["Introduction", "Regression", "Logistic Regression", "Bias Learning Methods",
                "Working with MATLAB", "Appendix A: Linear Algebra", "Appendix B: Matrix Calculus",
                "Appendix C: Probability", "Acknowledgements to Professors"]
    pdf = add_outline(write_text_pdf(["chapter"] * len(headings), tmp_path / "book.pdf"), headings)
    out = tmp_path / "course.md"
    extract_syllabus(pdf, "textbook", "Machine Learning", objective="Learning",
                     generate=exploding_generate, out_path=out)
    roots = load_roots(out)
    assert roots[:5] == headings[:5]
    assert roots[5] == "; ".join(headings[5:8])
    assert len(roots) == 6


def test_printed_toc_includes_appendices():
    assert parse_toc_lines("1 Regression .......... 1\nAppendix A: Linear Algebra .......... 42") == [
        "Regression", "Appendix A: Linear Algebra"]


def test_appendices_in_printed_toc_supplement_bookmarks(tmp_path):
    toc = "Contents\n1 Regression .......... 1\nAppendix A: Linear Algebra .......... 42"
    pdf = add_outline(write_text_pdf([toc, "chapter"], tmp_path / "book.pdf"), ["Regression"])
    assert sx.textbook_headings(pdf) == ["Regression", "Appendix A: Linear Algebra"]


def test_notes_multi_batch_reduce(tmp_path):
    long_pages = [p + " " + "filler " * 60 for p in NOTES_PAGES]  # > budget chunks
    pdf = write_text_pdf(long_pages, tmp_path / "long_notes.pdf")

    roots = notes_headings(
        pdf, "Signals Course", generate=dispatch_generate, budget=400
    )
    assert roots == ROOTS


def test_notes_split_truncated_excerpts_and_reuse_cache(tmp_path):
    pdf = write_text_pdf(["first " * 300, "second " * 300], tmp_path / "large.pdf")
    excerpts = []

    def generate(messages, system):
        content = messages[0]["content"]
        if system is sx.ROOTS_FROM_TEXT_SYSTEM:
            return "", {"finish_reason": "length"}
        if system is sx.EXCERPT_SYSTEM:
            excerpts.append(content)
            if len(content) > 1500:
                return "", {"finish_reason": "length"}
            return EXCERPT_JSON, {}
        return ROOTS_JSON, {}

    assert notes_headings(pdf, "Signals", generate=generate, budget=5000) == ROOTS
    assert any("first" in excerpt for excerpt in excerpts if len(excerpt) <= 1500)
    assert any("second" in excerpt for excerpt in excerpts if len(excerpt) <= 1500)
    successful_count = len([excerpt for excerpt in excerpts if len(excerpt) <= 1500])
    excerpts.clear()
    assert notes_headings(pdf, "Signals", generate=generate, budget=5000) == ROOTS
    assert not any(len(excerpt) <= 1500 for excerpt in excerpts)
    assert successful_count > 1


def test_notes_uses_cache_on_second_run(tmp_path):
    pdf = write_text_pdf(NOTES_PAGES, tmp_path / "notes2.pdf")

    first = notes_headings(pdf, "Signals Course", generate=roots_generate)
    # A second run that would explode if the LLM were called again:
    cached = notes_headings(pdf, "Signals Course", generate=exploding_generate)
    assert first == cached == ROOTS


def test_notes_without_text_raises(tmp_path):
    pdf = write_text_pdf(["", "", ""], tmp_path / "empty.pdf")
    with pytest.raises(ValueError, match="no extractable text"):
        notes_headings(pdf, "Empty", generate=roots_generate)


# ----------------------------- entry-point guards -----------------------------

def test_extract_rejects_unknown_kind(tmp_path):
    with pytest.raises(ValueError, match="kind"):
        extract_syllabus(
            tmp_path / "whatever.pdf", kind="slides",
            course_name="X", generate=roots_generate,
            out_path=tmp_path / "x.md",
        )


def test_extract_missing_local_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_syllabus(
            tmp_path / "ghost.pdf", kind="textbook",
            course_name="X", generate=roots_generate,
            out_path=tmp_path / "x.md",
        )


def test_write_course_md_round_trips(tmp_path):
    out = write_course_md("Round Trip", "Test objective", ROOTS[:6], tmp_path / "rt.md")
    parsed = parse_course_file(out)
    assert parsed["course name"] == "Round Trip"
    assert parsed["course objective"] == "Test objective"
    assert list(parsed["chapters"].values()) == ROOTS[:6]
    assert list(parsed["chapters"].keys()) == list(range(1, 7))


# ----------------------------- objective inference -----------------------------

def test_objective_inferred_when_omitted(tmp_path):
    pdf = add_outline(write_text_pdf(["chapter page"] * 8, tmp_path / "book.pdf"), ROOTS)

    out = tmp_path / "signals.md"
    extract_syllabus(
        pdf, kind="textbook", course_name="Signals and Systems",
        generate=roots_generate, out_path=out,
    )
    parsed = parse_course_file(out)
    assert parsed["course objective"] == OBJECTIVE


def test_explicit_objective_never_calls_the_llm(tmp_path):
    pdf = add_outline(write_text_pdf(["chapter page"] * 8, tmp_path / "book.pdf"), ROOTS)

    out = tmp_path / "signals.md"
    extract_syllabus(
        pdf, kind="textbook", course_name="Signals and Systems",
        objective="For computer engineering students.",
        generate=exploding_generate, out_path=out,
    )
    assert parse_course_file(out)["course objective"] == "For computer engineering students."


def test_infer_objective_uses_cache_on_second_run(tmp_path):
    pdf = add_outline(write_text_pdf(["chapter page"] * 8, tmp_path / "book.pdf"), ROOTS)

    first = sx.infer_objective(pdf, "Signals and Systems", "textbook", ROOTS,
                               generate=roots_generate)
    # A second run that would explode if the LLM were called again:
    cached = sx.infer_objective(pdf, "Signals and Systems", "textbook", ROOTS,
                                generate=exploding_generate)
    assert first == cached == OBJECTIVE


def test_infer_objective_prompt_carries_evidence(tmp_path):
    pdf = write_text_pdf(["Signals and Systems\nwritten for engineering undergraduates"],
                         tmp_path / "book.pdf")
    seen = {}

    def spy_generate(messages, system):
        seen["system"] = system
        seen["user"] = messages[0]["content"]
        return OBJECTIVE_JSON, {"input_tokens": 100, "output_tokens": 30}

    sx.infer_objective(pdf, "Signals and Systems", "lecture_notes",
                       ["Signals Basics"], generate=spy_generate)
    assert seen["system"] is sx.OBJECTIVE_SYSTEM
    assert "engineering undergraduates" in seen["user"]   # the opening-page sample
    assert "- Signals Basics" in seen["user"]             # the headings


def test_batch_pages_splits_oversized_pages_without_losing_text():
    text = "متن فارسی و TCP " * 1000
    batches = sx._batch_pages([(1, text)], budget=3000)
    assert all(sum(len(part) for _, part in batch) <= 3000 for batch in batches)
    assert "".join(part for batch in batches for _, part in batch) == text


def test_persian_notes_use_smaller_excerpts(tmp_path, monkeypatch):
    path = tmp_path / "persian.pdf"
    path.write_bytes(b"pdf")
    text = "آموزش شبکه های کامپیوتری و پروتکل TCP " * 200
    monkeypatch.setattr(sx, "PdfReader", lambda _: type("Reader", (), {"pages": [object()]})())
    monkeypatch.setattr(sx, "page_text", lambda *args: text)
    seen = []
    def fake_cached(cache, messages, system, response_model, generate):
        seen.append((system, messages[0]["content"]))
        return response_model(headings=["شبکه های کامپیوتری"]) if response_model is sx.ExcerptHeadings else response_model(roots=ROOTS[:6])
    monkeypatch.setattr(sx, "_cached_llm", fake_cached)
    assert len(sx.notes_headings(path, "شبکه")) == 6
    excerpts = [message for system, message in seen if system is sx.EXCERPT_SYSTEM]
    assert len(excerpts) > 1
    assert all(len(message) < 3200 for message in excerpts)
