"""Phase -1: build a course .md automatically from an uploaded document.

The caller declares what the file is (they know what they uploaded):

- ``textbook``:       the file is the course's source book. Headings come from
                      the book's own table of contents via a 3-step ladder:
                      1. the embedded PDF outline (bookmarks) -> if unusable,
                      2. regex-parsing the printed TOC pages -> if too thin,
                      3. one LLM call that reads the TOC pages and lists chapters.
- ``lecture_notes``: the professor's notes have no TOC, so every page is read,
                      batched within a character budget, and the LLM distills
                      6-10 top-level headings from the notes' actual content
                      (one call when everything fits the budget; otherwise
                      per-excerpt headings + one reduce call).

The result is written as ``courses/<slug>.md`` in the exact format that
``stage_01_syllabus/syllabus.py`` parses and
``stage_03_decomposition/decompose.py``'s ``load_roots()`` expects
(6-10 numbered roots). Unless the caller passes an objective string, the
LLM also infers the course objective from the document's own opening pages
(preface, introduction) and it lands in the .md header. Every LLM call and
every URL download is cached under ``courses/cache/`` keyed by the file's
sha256, so interrupted runs never pay twice — the same discipline as every
other phase of the pipeline.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Literal, Optional, Union

from pypdf import PdfReader
from knowledge_graph.pdf_text import page_text
from knowledge_graph.language import detect_language
from knowledge_graph.text import normalize_text

from knowledge_graph.stages.stage_01_syllabus.syllabus import COURSES_DIR, parse_course_file
from .syllabus_extract_prompts import (
    CONSOLIDATE_SYSTEM,
    EXCERPT_SYSTEM,
    OBJECTIVE_SYSTEM,
    ROOTS_FROM_LISTS_SYSTEM,
    ROOTS_FROM_TEXT_SYSTEM,
    TOC_LLM_SYSTEM,
    build_consolidate_messages,
    build_excerpt_messages,
    build_objective_messages,
    build_roots_from_lists_messages,
    build_roots_from_text_messages,
    build_toc_llm_messages,
)
from knowledge_graph.llm.client import GenerateFn, call_llm
from knowledge_graph.llm.schemas import (
    CourseObjective,
    ExcerptHeadings,
    RootsOutput,
    TocChapters,
)

DocKind = Literal["textbook", "lecture_notes"]

MIN_ROOTS, MAX_ROOTS = 6, 10      # the load_roots contract in stage_03_decomposition/decompose.py
CHAR_BUDGET = 12_000              # ~3k tokens per excerpt, LLM_MAX_TOKENS-safe
SCAN_LIMIT = 35                    # how deep to look for the printed TOC

CACHE_DIR = COURSES_DIR / "cache"  # LLM + download cache; add to .gitignore

FRONT_BACK_MATTER = {
    "about the author", "about the authors", "acknowledgements", "acknowledgments",
    "appendix", "appendices", "answers", "answer key", "back matter", "bibliography",
    "colophon", "contents", "cover", "credits", "copyright", "dedication",
    "errata", "foreword", "front matter", "glossary", "index", "preface",
    "references", "series page", "title page", "table of contents",
    "فهرست", "فهرست مطالب", "مقدمه", "پیشگفتار", "منابع", "نمایه",
}


# ----------------------------- input: file or URL -----------------------------

def fetch_document(source: Union[str, Path]) -> Path:
    """Local path or URL -> a local PDF on disk (URLs download once, cached)."""
    src = str(source)
    if not src.lower().startswith(("http://", "https://")):
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"document not found on disk: {path}")
        return path

    import requests  # lazy: only needed for URL inputs

    dest = CACHE_DIR / f"url_{hashlib.sha256(src.encode()).hexdigest()[:16]}.pdf"
    if dest.exists():
        return dest
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with requests.get(src, stream=True, timeout=120) as r:
        r.raise_for_status()
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(chunk_size=1 << 16):
                fh.write(chunk)
        tmp.rename(dest)
    return dest


# ----------------------------- shared helpers -----------------------------

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _cache_path(doc: Path, stage: str) -> Path:
    return CACHE_DIR / f"{_sha256(doc)[:16]}_{stage}.json"


def _cached_llm(cache: Path, messages: list[dict], system: str, response_model, generate=None):
    """call_llm with the pipeline's usual cache discipline."""
    if cache.exists():
        return response_model.model_validate_json(cache.read_text(encoding="utf-8"))
    out = call_llm(
        messages=messages, response_model=response_model, system=system, generate=generate
    )
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(out.model_dump_json(indent=2), encoding="utf-8")
    return out


def _norm_title(title: str) -> str:
    """Normalize a raw heading: strip numbering prefixes, dot leaders, page refs."""
    s = unicodedata.normalize("NFKD", title)
    s = re.sub(r"^\s*(?:chapter|part|unit|lesson|فصل|بخش|درس)\s+\d+\s*[:.\-)،]?\s*", "", s, flags=re.I)
    s = re.sub(r"^\s*\d+\s*[:.\-)،]\s*", "", s)
    s = re.sub(r"(?:\s*\.\s*){2,}\s*\d*\s*$", "", s)      # trailing dot leaders / page
    s = re.sub(r"[.\s]+$", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_matter(title: str) -> bool:
    t = re.sub(r"\s+", " ", title.strip().lower())
    if t in FRONT_BACK_MATTER:
        return True
    return bool(
        re.fullmatch(r"(?:[ivxlc]+\.?|[a-z]\.?|part\s+[ivxlc\d]+)", t)
        or re.fullmatch(r"appendix\s+[a-z0-9]+(?:\s+[a-z0-9]+)*", t)
    )


def filter_headings(raw: list[str]) -> list[str]:
    """Clean, drop front/back matter, dedupe; order preserved."""
    seen, out = set(), []
    for r in raw:
        t = _norm_title(r)
        if len(t) < 3 or _is_matter(t):
            continue
        if (k := normalize_text(t)) in seen:
            continue
        seen.add(k)
        out.append(t)
    return out


# ----------------------------- textbook: the 3-step ladder -----------------------------

def outline_headings(reader: PdfReader) -> list[str]:
    """Top-level bookmark titles; falls one level deeper when the outline is just
    a few 'Part' wrappers around the real chapters."""
    entries: list[tuple[int, str]] = []

    def walk(items, depth: int) -> None:
        for it in items:
            if isinstance(it, list):
                walk(it, depth + 1)
            else:
                title = str(getattr(it, "title", "") or "").strip()
                if title:
                    entries.append((depth, title))

    try:
        outline = reader.outline
    except Exception:
        outline = []
    if outline:
        walk(outline if isinstance(outline, list) else [outline], 0)

    top = [t for d, t in entries if d == 0]
    if len(top) >= MIN_ROOTS:
        return top
    one_deep = [t for d, t in entries if d <= 1]
    return one_deep if len(one_deep) > len(top) else top


DOT_LEADER_LINE = re.compile(
    r"^\s*(?:chapter\s+)?(?P<num>\d{1,2})\s*[.):]?\s+(?P<title>.+?)"
    r"(?:(?:\s*\.\s*){3,}|\s{2,})\s*(?:p\.\s*)?\d{1,4}\s*$",
    re.I,
)
GAP_LINE = re.compile(
    r"^\s*(?:chapter\s+)?(?P<num>\d{1,2})\s*[.):]?\s+(?P<title>.+?)"
    r"\s{2,}(?:p\.\s*)?\d{1,4}\s*$",
    re.I,
)
CHAPTER_ONLY_LINE = re.compile(
    r"^\s*chapter\s+(?P<num>\d{1,2})\s*[.):]?\s+(?P<title>.+?)\s*$",
    re.I,
)
TOC_TITLE_LINE = re.compile(r"^\s*(?:table\s+of\s+contents|contents)\s*$", re.I)


def parse_toc_lines(text: str) -> list[str]:
    """Top-level chapter titles out of raw TOC page text (printed-layout aware)."""
    out: list[str] = []
    for line in text.splitlines():
        m = DOT_LEADER_LINE.match(line) or GAP_LINE.match(line) or CHAPTER_ONLY_LINE.match(line)
        if not m:
            continue
        title = m.group("title").strip()
        # subsection rows ('1.1 What is X ... 5') must never slip through
        if re.match(r"^\d+[.\s]*\d", title) or re.match(r"^\d+\.\d+", title):
            continue
        out.append(title)
    return out


def _toc_density(text: str) -> int:
    return sum(
        1
        for line in text.splitlines()
        if DOT_LEADER_LINE.match(line) or GAP_LINE.match(line) or CHAPTER_ONLY_LINE.match(line)
    )


def find_toc_pages(reader: PdfReader, scan_limit: int = SCAN_LIMIT, doc: Optional[Path] = None) -> list[int]:
    """Pages holding the printed TOC: the first page that announces itself as
    'Contents' (or whose head is full of TOC-style lines), plus the contiguous
    pages that keep looking like TOC."""
    n = len(reader.pages)
    start: Optional[int] = None
    for i in range(min(scan_limit, n)):
        text = page_text(reader.pages[i], doc, i) if doc else reader.pages[i].extract_text() or ""
        head = [l.strip() for l in text.splitlines() if l.strip()][:6]
        if any(TOC_TITLE_LINE.match(l) or normalize_text(l) in {"فهرست", "فهرست مطالب"} for l in head):
            start = i
            break
        if _toc_density(text) >= 5:
            start = i
            break
    if start is None:
        return []

    pages = [start]
    for i in range(start + 1, min(start + 6, n)):
        text = page_text(reader.pages[i], doc, i) if doc else reader.pages[i].extract_text() or ""
        head = [l.strip() for l in text.splitlines() if l.strip()][:6]
        if _toc_density(text) >= 3 or any(TOC_TITLE_LINE.match(l) or normalize_text(l) in {"فهرست", "فهرست مطالب"} for l in head):
            pages.append(i)
        else:
            break
    return pages


def textbook_headings(doc: Path, generate: Optional[GenerateFn] = None) -> list[str]:
    """3-step ladder: embedded outline -> printed-TOC parse -> LLM on the TOC pages."""
    reader = PdfReader(str(doc))

    headings = filter_headings(outline_headings(reader))       # step 1
    if len(headings) >= MIN_ROOTS:
        return headings

    toc_pages = find_toc_pages(reader, doc=doc)               # step 2
    if toc_pages:
        toc_text = "\n".join(page_text(reader.pages[i], doc, i) for i in toc_pages)
        headings = filter_headings(parse_toc_lines(toc_text))
        if len(headings) >= MIN_ROOTS:
            return headings

        if toc_text.strip():                                   # step 3
            out = _cached_llm(
                _cache_path(doc, "toc_llm"),
                build_toc_llm_messages(toc_text), TOC_LLM_SYSTEM, TocChapters, generate,
            )
            return filter_headings([c.title for c in out.chapters])

    raise ValueError(
        "textbook mode could not find a usable table of contents "
        f"(outline entries: {len(headings)}; TOC pages found: {toc_pages or 'none'}). "
        "Check the file, or pass kind='lecture_notes' if this document is the "
        "professor's notes."
    )


# ----------------------------- lecture notes: read every page -----------------------------

def _batch_pages(
    pages: list[tuple[int, str]], budget: int = CHAR_BUDGET
) -> list[list[tuple[int, str]]]:
    """Group (page_no, text) into batches that fit the character budget."""
    batches, current, size = [], [], 0
    if budget < 1:
        raise ValueError("The excerpt character budget must be positive.")
    for page_number, text in pages:
        for offset in range(0, len(text), budget):
            part = text[offset:offset + budget]
            if current and size + len(part) > budget:
                batches.append(current)
                current, size = [], 0
            current.append((page_number, part))
            size += len(part)
    if current:
        batches.append(current)
    return batches


def _render(pages: list[tuple[int, str]]) -> str:
    return "\n\n".join(
        f"===== page {n} =====\n{text.strip()}" for n, text in pages if text.strip()
    )


def notes_headings(
    doc: Path, course_name: str, generate: Optional[GenerateFn] = None,
    budget: int = CHAR_BUDGET,
) -> list[str]:
    """Every page is read; batched text is distilled into 6-10 roots."""
    reader = PdfReader(str(doc))
    pages = [(i, page_text(reader.pages[i], doc, i)) for i in range(len(reader.pages))]
    if not any(t.strip() for _, t in pages):
        raise ValueError(
            "no extractable text in this PDF (scanned images need OCR first); "
            "cannot derive headings from lecture notes."
        )

    if detect_language(text for _, text in pages) == "fa":
        budget = min(budget, 3000)
    batches = _batch_pages(pages, budget)
    if len(batches) == 1:
        out = _cached_llm(
            _cache_path(doc, "notes_roots"),
            build_roots_from_text_messages(course_name, _render(batches[0])),
            ROOTS_FROM_TEXT_SYSTEM, RootsOutput, generate,
        )
        return list(out.roots)

    heading_lists: list[list[str]] = []
    for i, batch in enumerate(batches):
        excerpt = _render(batch)
        fingerprint = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()[:12]
        out = _cached_llm(
            _cache_path(doc, f"notes_excerpt_{i}_{fingerprint}"),
            build_excerpt_messages(i, len(batches), excerpt),
            EXCERPT_SYSTEM, ExcerptHeadings, generate,
        )
        heading_lists.append(list(out.headings))

    reduce_messages = build_roots_from_lists_messages(course_name, heading_lists)
    reduce_fingerprint = hashlib.sha256(reduce_messages[0]["content"].encode("utf-8")).hexdigest()[:12]
    out = _cached_llm(
        _cache_path(doc, f"notes_reduce_{reduce_fingerprint}"),
        reduce_messages,
        ROOTS_FROM_LISTS_SYSTEM, RootsOutput, generate,
    )
    return list(out.roots)


# ----------------------------- output -----------------------------

def consolidate(headings: list[str], doc: Path, generate: Optional[GenerateFn] = None) -> list[str]:
    """Books with more than MAX_ROOTS chapters: merge close ones (LLM) down to 6-10."""
    out = _cached_llm(
        _cache_path(doc, "consolidate"),
        build_consolidate_messages(headings), CONSOLIDATE_SYSTEM, RootsOutput, generate,
    )
    return list(out.roots)


def _slugify(name: str) -> str:
    s = normalize_text(name)
    s = re.sub(r"[^\w]+", "_", s, flags=re.UNICODE).strip("_")
    return s or "course"


def infer_objective(
    doc: Path, course_name: str, kind: DocKind, headings: list[str],
    generate: Optional[GenerateFn] = None, sample_pages: int = 8,
) -> str:
    """Let the LLM state the course objective from the document itself.

    A textbook says who it is for in its preface or introduction; lecture
    notes reveal level and audience in their opening pages. The extracted
    headings ride along as context. One call, cached per file (sha256), the
    same discipline as every other LLM step of the pipeline.
    """
    reader = PdfReader(str(doc))
    sample = "\n".join(
        page_text(reader.pages[i], doc, i)
        for i in range(min(sample_pages, len(reader.pages)))
    )
    out = _cached_llm(
        _cache_path(doc, "objective"),
        build_objective_messages(course_name, kind, headings, sample),
        OBJECTIVE_SYSTEM, CourseObjective, generate,
    )
    return out.objective


def write_course_md(
    course_name: str, objective: str, roots: list[str], out_path: Path
) -> Path:
    lines = [f"course name: {course_name}"]
    if objective:
        lines.append(f"Course objective: {objective}")
    lines.append("")
    lines += [f"{i}: {r}" for i, r in enumerate(roots, 1)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# ----------------------------- entry point -----------------------------

def extract_syllabus(
    source: Union[str, Path],
    kind: DocKind,
    course_name: str,
    objective: Optional[str] = None,
    generate: Optional[GenerateFn] = None,
    out_path: Optional[Path] = None,
) -> Path:
    """Document (local path or URL) + declared kind -> courses/<slug>.md.

    The kind is declared by the caller because they know what they uploaded:
    'textbook' pulls the book's own TOC headings; 'lecture_notes' reads every
    page and distills headings from the notes' content.

    ``objective=None`` (the default) lets the LLM infer the course objective
    from the document's own opening pages; a string is written verbatim.
    """
    if kind not in ("textbook", "lecture_notes"):
        raise ValueError(f"kind must be 'textbook' or 'lecture_notes', got {kind!r}")

    doc = fetch_document(source)
    if kind == "textbook":
        headings = textbook_headings(doc, generate=generate)
    else:
        headings = notes_headings(doc, course_name, generate=generate)

    if len(headings) < MIN_ROOTS:
        raise ValueError(f"only {len(headings)} usable headings found — need {MIN_ROOTS}")
    if len(headings) > MAX_ROOTS:
        headings = consolidate(headings, doc, generate=generate)

    if objective is None:
        objective = infer_objective(doc, course_name, kind, headings, generate=generate)
        print(f"= objective inferred from the document: {objective}")

    path = out_path or COURSES_DIR / f"{_slugify(course_name)}.md"
    write_course_md(course_name, objective, headings, path)

    parsed = parse_course_file(path)          # round-trip sanity check
    if not parsed["chapters"]:
        raise RuntimeError(f"wrote {path} but it does not parse back — this is a bug")
    print(f"= {path.name}: {len(parsed['chapters'])} roots extracted ({kind})")
    return path


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Extract a course .md from a PDF")
    ap.add_argument("source", help="path or URL of the PDF")
    ap.add_argument("--kind", required=True, choices=["textbook", "lecture_notes"])
    ap.add_argument("--name", required=True, help="course name, e.g. 'Computer Networks'")
    ap.add_argument("--objective", default=None,
                    help="course objective (default: the LLM infers it from the document)")
    ap.add_argument("--out", default=None, help="output .md path (default: courses/<slug>.md)")
    args = ap.parse_args()
    extract_syllabus(
        args.source, args.kind, args.name, args.objective,
        out_path=Path(args.out) if args.out else None,
    )
