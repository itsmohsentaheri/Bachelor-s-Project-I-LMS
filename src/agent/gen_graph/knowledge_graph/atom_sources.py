"""Self-contained source snapshots for learning atoms.

An atom's *source passages* are a complete, immutable snapshot of the textbook
chunks that support it. They live inside the atom (and are persisted on the
Neo4j ``Atom`` node) so teaching, assessment and citation never need the
temporary CSV chunk store at runtime.

This module is deliberately dependency-free (no database, no LLM). It owns:

* the passage schema + content hashing,
* extraction-quality metadata,
* evidence-based source-type classification,
* deterministic source-relevance verification.

Provenance (where text came from) and relevance (whether it supports the atom)
are kept separate on purpose: a passage can have valid provenance and still be
irrelevant.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import unicodedata
from typing import Any, Callable, Iterable, Mapping

from knowledge_graph.text import normalize_text


SOURCE_SNAPSHOT_VERSION = 1

PROVENANCE_VALUES = ("document", "graph_metadata", "unknown")

SOURCE_TYPES = (
    "theoretical_explanation",
    "worked_example",
    "exercise",
    "table_or_figure",
    "toc_entry",
    "unknown",
)

SOURCE_COVERAGE_STATUSES = (
    "verified",
    "semantically_verified",
    "unverified",
    "insufficient",
)

EXTRACTION_QUALITY_STATUSES = ("ok", "degraded", "failed", "unknown")

# Extraction-quality thresholds. These are deliberately conservative: a page
# that looks clean at the character level can still be corrupted when the PDF
# font's ToUnicode CMap is incomplete, so ``unmapped_glyph_ratio`` is the
# primary signal and ``invalid_char_ratio == 0`` is never treated as proof.
#
# Threshold rationale (measured on the investigated 144-page Persian PDF):
# * 1% unmapped flags 120/144 pages. Raising it to 2% would miss page 96
#   (1.76%) and page 78 (2.26%), which the regression suite requires to be
#   flagged. The document genuinely has widespread incomplete ToUnicode
#   coverage, so we keep the conservative threshold and treat ``degraded`` as a
#   warning rather than a rejection.
# * ``nul_char_ratio`` is a separate diagnostic. On the investigated PDF it
#   tracks ``unmapped_glyph_ratio`` closely (NULs are a common symptom of
#   missing mappings) but it also works when the PDF glyph signal is
#   unavailable (e.g. poppler), so it has its own conservative threshold.
# * Arabic presentation forms are valid Unicode and are normalised for downstream
#   text; they are recorded but never treated as corruption.
UNMAPPED_GLYPH_DEGRADED_THRESHOLD = 0.01
NUL_CHAR_DEGRADED_THRESHOLD = 0.01
INVALID_CHAR_FAILED_THRESHOLD = 0.05
MIN_EXTRACTED_CHARS = 8

_PERSIAN_STOPWORDS = frozenset({
    "در", "و", "از", "به", "که", "را", "با", "برای", "این", "آن", "های", "ها",
    "یی", "یا", "بر", "تا", "هم", "نیز", "یک", "دو", "است", "باشد", "بود",
    "می", "شود", "کند", "شده", "صورت", "بین", "روی", "پس", "اما", "اگر",
})
_ENGLISH_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "into", "then", "than", "can", "will", "not", "but", "its", "their", "has",
    "have", "had", "which", "when", "where", "how", "why", "what", "who", "you",
    "your", "our", "they", "them", "use", "used", "using", "one", "two", "also",
    "such", "each", "more", "most", "some", "any", "all", "may", "must", "should",
})
_STOPWORDS = _PERSIAN_STOPWORDS | _ENGLISH_STOPWORDS

_TOC_CUES = ("فهرست مطالب", "فهرست", "table of contents", "contents")
_EXERCISE_CUES = (
    "تمرینات", "تمرین", "مسائل", "پرسش", "سوال", "سؤال",
    "exercises", "exercise", "problem set", "problems", "review questions",
)
_EXAMPLE_CUES = (
    "مثال حل", "حل شده", "حل‌شده", "worked example", "example", "solution",
    "مثال",
)
_FIGURE_CUES = ("شکل", "جدول", "figure", "fig.", "table")

_FORMULA_RE = re.compile(r"[=Σσμ]|\b[a-zA-Z]\s*=")
_TOKEN_RE = re.compile(r"[0-9a-z\u0600-\u06ff]+")
_CHUNK_RE = re.compile(r"_p(\d+)_c(\d+)$")


# ----------------------------- hashing + quality -----------------------------

def content_hash(text: str) -> str:
    """SHA-256 of the exact passage text (integrity check for snapshots)."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _text_signals(text: str) -> dict[str, float]:
    """Character-level extraction signals that do not need the PDF itself."""
    visible = [char for char in text if not char.isspace()]
    if not visible:
        return {
            "invalid_char_ratio": 0.0,
            "nul_char_ratio": 0.0,
            "presentation_form_ratio": 0.0,
            "char_count": 0,
        }
    # NUL is measured separately: it is a common symptom of a missing ToUnicode
    # mapping but can also come from other causes, so we never collapse it into
    # the generic invalid-character ratio.
    nul = sum(char == "\x00" for char in visible)
    invalid = sum(
        char == "\ufffd"
        or (unicodedata.category(char) in {"Co", "Cc"} and char != "\x00")
        for char in visible
    )
    forms = sum(1 for char in visible if "\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff")
    return {
        "invalid_char_ratio": invalid / len(visible),
        "nul_char_ratio": nul / len(visible),
        "presentation_form_ratio": forms / len(visible),
        "char_count": len(text),
    }


def effective_unmapped_glyph_ratio(unmapped_glyph_ratio: float | None,
                                   type0_unmapped_glyph_ratio: float | None) -> float | None:
    """Prefer the Type0-specific ratio when available.

    Simple fonts map every byte through their encoding, so including them in the
    denominator dilutes the composite-font signal that actually corrupts Persian
    text. The aggregate ratio is kept for backward compatibility and used only
    when no Type0 glyphs were drawn.
    """
    if type0_unmapped_glyph_ratio is not None:
        return type0_unmapped_glyph_ratio
    return unmapped_glyph_ratio


def _quality_status(text: str, signals: Mapping[str, float],
                    unmapped_glyph_ratio: float | None,
                    *,
                    type0_unmapped_glyph_ratio: float | None = None,
                    nul_char_ratio: float | None = None) -> str:
    """Classify extraction quality as ok / degraded / failed / unknown.

    ``unknown`` is returned when the PDF-level signal (ToUnicode coverage) is
    unavailable and the text shows no problems — we never claim success just
    because there are no obvious invalid characters.
    """
    if not text.strip():
        return "failed"
    if signals["invalid_char_ratio"] >= INVALID_CHAR_FAILED_THRESHOLD or text.count("\ufffd") >= 3:
        return "failed"
    effective_unmapped = effective_unmapped_glyph_ratio(
        unmapped_glyph_ratio, type0_unmapped_glyph_ratio
    )
    if effective_unmapped is not None and effective_unmapped >= UNMAPPED_GLYPH_DEGRADED_THRESHOLD:
        return "degraded"
    if signals["invalid_char_ratio"] > 0:
        return "degraded"
    if nul_char_ratio is not None and nul_char_ratio >= NUL_CHAR_DEGRADED_THRESHOLD:
        return "degraded"
    if signals["char_count"] < MIN_EXTRACTED_CHARS:
        return "degraded"
    if effective_unmapped is None:
        return "unknown"
    return "ok"


def extraction_metadata(text: str, *, extractor: str | None = None,
                        unmapped_glyph_ratio: float | None = None,
                        coverage: Mapping[str, Any] | None = None,
                        page_index: int | None = None,
                        printed_page_number: int | None = None,
                        ocr: Mapping[str, Any] | None = None,
                        raw_text: str | None = None) -> dict[str, Any]:
    """Preserve extraction-quality information so unreliable text can be flagged.

    The PDF extraction stage (``pdf_text``) computes ``unmapped_glyph_ratio``
    from the font ToUnicode coverage and passes it in (optionally with the
    Type0/simple breakdown via ``coverage``). When the metadata is derived only
    from already-extracted text (legacy chunks), that signal is ``None`` and a
    clean-looking passage is reported as ``unknown`` rather than ``ok``.

    ``raw_text`` is the *original* extraction before presentation-form
    normalisation. ``presentation_form_ratio`` and ``nul_char_ratio`` are
    measured on it, while ``invalid_char_ratio`` and
    ``normalized_presentation_form_ratio`` describe the stored (normalised)
    text. This keeps the quality signal that normalisation would otherwise erase.
    """
    source = text or ""
    signals = _text_signals(source)
    raw_signals = _text_signals(raw_text) if raw_text is not None else signals
    cov = dict(coverage or {})
    if unmapped_glyph_ratio is None:
        unmapped_glyph_ratio = cov.get("unmapped_glyph_ratio")
    type0_ratio = cov.get("type0_unmapped_glyph_ratio")
    quality = _quality_status(
        source, signals, unmapped_glyph_ratio,
        type0_unmapped_glyph_ratio=type0_ratio,
        nul_char_ratio=raw_signals["nul_char_ratio"],
    )

    def _rounded(value: Any) -> float | None:
        return None if value is None else round(float(value), 4)

    return {
        "extractor": extractor or os.getenv("GRAPH_PDF_EXTRACTOR", "pypdf").strip().lower() or "pypdf",
        "quality_status": quality,
        "invalid_char_ratio": round(signals["invalid_char_ratio"], 4),
        "nul_char_ratio": round(raw_signals["nul_char_ratio"], 4),
        "presentation_form_ratio": round(raw_signals["presentation_form_ratio"], 4),
        "normalized_presentation_form_ratio": round(signals["presentation_form_ratio"], 4),
        "unmapped_glyph_ratio": _rounded(unmapped_glyph_ratio),
        "type0_unmapped_glyph_ratio": _rounded(type0_ratio),
        "type0_total_glyphs": cov.get("type0_total_glyphs"),
        "type0_unmapped_glyphs": cov.get("type0_unmapped_glyphs"),
        "simple_unmapped_glyph_ratio": _rounded(cov.get("simple_unmapped_glyph_ratio")),
        "simple_total_glyphs": cov.get("simple_total_glyphs"),
        "simple_unmapped_glyphs": cov.get("simple_unmapped_glyphs"),
        "total_glyphs": cov.get("total_glyphs"),
        "unmapped_glyphs": cov.get("unmapped_glyphs"),
        "char_count": signals["char_count"],
        "page_index": page_index,
        "printed_page_number": printed_page_number,
        "ocr": dict(ocr) if ocr else None,
        "snapshot_version": SOURCE_SNAPSHOT_VERSION,
    }


# ----------------------------- source classification -----------------------------

def classify_source_type(text: str) -> str:
    """Evidence-based classification of a passage's role in the textbook.

    Never used to *exclude* worked examples automatically: the classifier only
    labels a passage, and relevance verification decides whether it supports a
    specific learning objective.
    """
    raw = text or ""
    normalized = normalize_text(raw)
    if not normalized:
        return "unknown"

    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    dotted = sum(1 for line in lines if re.search(r"[.…]{3,}\s*\d*\s*$", line))
    if any(cue in normalized for cue in _TOC_CUES) or (
        len(lines) >= 2 and dotted / len(lines) >= 0.5
    ):
        return "toc_entry"

    exercise_hits = sum(1 for cue in _EXERCISE_CUES if cue in normalized)
    if exercise_hits:
        return "exercise"

    if any(cue in normalized for cue in _EXAMPLE_CUES):
        return "worked_example"

    if any(cue in normalized for cue in _FIGURE_CUES) and re.search(
        r"(شکل|جدول|figure|table)\s*[0-9\u06f0-\u06f9]", normalized
    ):
        return "table_or_figure"

    if len(normalized) >= 40 or _FORMULA_RE.search(normalized):
        return "theoretical_explanation"
    return "unknown"


# ----------------------------- passage construction -----------------------------

def _as_page(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    text = str(value).strip()
    if not text:
        return None
    # Normalize Persian/Arabic digits before parsing.
    digits = "".join(
        str(ord(char) - 0x06F0) if "\u06f0" <= char <= "\u06f9"
        else str(ord(char) - 0x0660) if "\u0660" <= char <= "\u0669"
        else char
        for char in text
    )
    try:
        number = int(digits)
    except (TypeError, ValueError):
        return None
    return number if number >= 1 else None


def parse_page_number(value: Any) -> int | None:
    """Public helper: parse a positive page number (Latin or Persian/Arabic digits)."""
    return _as_page(value)


def _normalize_provenance(value: Any, chunk_id: str, document_id: str) -> str:
    if value in PROVENANCE_VALUES:
        return str(value)
    if document_id and chunk_id and re.fullmatch(re.escape(document_id[:16]) + r"_graph_\d+", chunk_id):
        return "graph_metadata"
    if document_id and chunk_id and re.fullmatch(re.escape(document_id[:16]) + r"_p\d+_c\d+", chunk_id):
        return "document"
    return "unknown"


def infer_document_id(chunk: Mapping[str, Any], fallback: str | None = None) -> str:
    """Best-effort document identity for a chunk that predates document_id fields."""
    for key in ("document_id", "source_id"):
        value = chunk.get(key)
        if value:
            return str(value)
    if fallback:
        return str(fallback)
    chunk_id = str(chunk.get("chunk_id") or "")
    match = re.match(r"([A-Za-z0-9]+)_p\d+_c\d+$", chunk_id)
    return match.group(1) if match else ""


def build_source_passage(chunk: Mapping[str, Any], document_id: str | None = None,
                         *, order: int = 0) -> dict[str, Any]:
    """Turn one chunk-store row into a complete, immutable source snapshot."""
    text = chunk.get("text")
    if text is None:
        text = chunk.get("content")
    text = "" if text is None else str(text)

    page = chunk.get("page_number")
    if page is None:
        page = chunk.get("page")
    page_number = _as_page(page)
    page_index = chunk.get("page_index")
    page_index = _as_page(page_index if page_index is not None else page)
    printed_page_number = _as_page(chunk.get("printed_page_number"))

    chunk_id = str(chunk.get("chunk_id") or "")
    doc_id = infer_document_id(chunk, document_id)
    provenance = _normalize_provenance(chunk.get("provenance"), chunk_id, doc_id)
    if provenance == "graph_metadata":
        # Graph metadata is not textbook evidence and has no real page number.
        page_number = None
        page_index = None
        printed_page_number = None

    source_type = chunk.get("source_type")
    if source_type not in SOURCE_TYPES:
        source_type = classify_source_type(text)

    extraction = chunk.get("extraction_metadata")
    if not isinstance(extraction, dict) or extraction.get("quality_status") not in EXTRACTION_QUALITY_STATUSES:
        extraction = extraction_metadata(text)

    return {
        "chunk_id": chunk_id,
        "document_id": doc_id,
        "text": text,
        "page_number": page_number,
        "page_index": page_index,
        "printed_page_number": printed_page_number,
        "provenance": provenance,
        "source_type": source_type,
        "content_hash": content_hash(text),
        "extraction_metadata": extraction,
        "order": int(order),
        "snapshot_version": SOURCE_SNAPSHOT_VERSION,
    }


def build_source_passages(chunks: Iterable[Mapping[str, Any]],
                          document_id: str | None = None) -> list[dict[str, Any]]:
    """Build snapshots for ``chunks`` in order, de-duplicating by ``chunk_id``."""
    passages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for chunk in chunks:
        chunk_id = str(chunk.get("chunk_id") or "")
        if chunk_id and chunk_id in seen:
            continue
        if chunk_id:
            seen.add(chunk_id)
        passages.append(build_source_passage(chunk, document_id, order=len(passages)))
    return passages


# ----------------------------- validation -----------------------------

def validate_passage(passage: Mapping[str, Any], *, document_id: str | None = None) -> list[str]:
    """Return a list of integrity errors for one snapshot (empty means valid)."""
    errors: list[str] = []
    if not isinstance(passage, Mapping):
        return ["passage is not an object"]
    chunk_id = str(passage.get("chunk_id") or "")
    if not chunk_id:
        errors.append("missing chunk_id")
    text = passage.get("text")
    if not isinstance(text, str) or not text.strip():
        errors.append(f"{chunk_id or '<passage>'}: missing text")
    elif passage.get("content_hash") != content_hash(text):
        errors.append(f"{chunk_id or '<passage>'}: content_hash mismatch")
    provenance = passage.get("provenance")
    if provenance not in PROVENANCE_VALUES:
        errors.append(f"{chunk_id or '<passage>'}: invalid provenance {provenance!r}")
    page = passage.get("page_number")
    if page is not None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            errors.append(f"{chunk_id or '<passage>'}: invalid page_number {page!r}")
        elif provenance == "graph_metadata":
            errors.append(f"{chunk_id or '<passage>'}: graph_metadata must not carry a page number")
    if passage.get("source_type") not in SOURCE_TYPES:
        errors.append(f"{chunk_id or '<passage>'}: invalid source_type {passage.get('source_type')!r}")
    for field in ("page_index", "printed_page_number"):
        value = passage.get(field)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            errors.append(f"{chunk_id or '<passage>'}: invalid {field} {value!r}")
    extraction = passage.get("extraction_metadata")
    if extraction is not None:
        if not isinstance(extraction, Mapping):
            errors.append(f"{chunk_id or '<passage>'}: extraction_metadata must be an object")
        elif extraction.get("quality_status") not in EXTRACTION_QUALITY_STATUSES:
            errors.append(
                f"{chunk_id or '<passage>'}: invalid extraction quality_status "
                f"{extraction.get('quality_status')!r}"
            )
    if document_id and passage.get("document_id") and passage.get("document_id") != document_id:
        errors.append(f"{chunk_id or '<passage>'}: document_id mismatch")
    return errors


def validate_source_passages(passages: Iterable[Mapping[str, Any]],
                             *, document_id: str | None = None) -> dict[str, Any]:
    errors: list[str] = []
    chunk_ids: list[str] = []
    for passage in passages:
        errors.extend(validate_passage(passage, document_id=document_id))
        chunk_ids.append(str(passage.get("chunk_id") or ""))
    if len(chunk_ids) != len(set(chunk_ids)):
        errors.append("duplicate chunk_id in source_passages")
    orders = [passage.get("order") for passage in passages]
    if all(isinstance(order, int) for order in orders) and orders != sorted(orders):
        errors.append("source_passages are not in order")
    return {"ok": not errors, "errors": errors, "chunk_ids": chunk_ids}


# ----------------------------- relevance verification -----------------------------

def _tokenize(text: str) -> list[str]:
    normalized = normalize_text(text)
    return [token for token in _TOKEN_RE.findall(normalized) if len(token) >= 3 and token not in _STOPWORDS]


def atom_query_terms(atom: Mapping[str, Any]) -> dict[str, float]:
    """Weighted concept terms drawn from every available piece of atom context."""
    weights: dict[str, float] = {}

    def add(text: Any, weight: float) -> None:
        for token in _tokenize(str(text or "")):
            weights[token] = max(weights.get(token, 0.0), float(weight))

    add(atom.get("title"), 3.0)
    add(atom.get("summary"), 2.0)
    # The objective restates the concept; keep it as supporting context so a
    # long objective cannot drown out the title/summary concept terms.
    add(atom.get("learning_objective"), 1.0)
    for term in atom.get("concept_terms") or []:
        add(term, 2.0)
    for formula in atom.get("formulas") or []:
        add(formula, 2.0)
    return weights


def _term_in_text(term: str, normalized_text: str) -> bool:
    if term in normalized_text:
        return True
    # Persian words in corrupted PDF text often lose a suffix; allow a long
    # prefix match for non-ASCII terms only (avoids English false positives).
    if not term.isascii() and len(term) >= 5 and term[:5] in normalized_text:
        return True
    return False


def _idf(terms: Mapping[str, float], corpus_texts: list[str]) -> dict[str, float]:
    if not corpus_texts:
        return {term: 1.0 for term in terms}
    total = len(corpus_texts)
    idf: dict[str, float] = {}
    for term in terms:
        df = sum(1 for text in corpus_texts if _term_in_text(term, text))
        idf[term] = math.log((total + 1) / (df + 1)) + 1.0
    return idf


def score_passage(terms: Mapping[str, float], idf: Mapping[str, float],
                  passage_text: str) -> dict[str, Any]:
    normalized = normalize_text(passage_text)
    matched = [term for term in terms if _term_in_text(term, normalized)]
    total_weight = sum(terms[term] * idf.get(term, 1.0) for term in terms) or 1.0
    matched_weight = sum(terms[term] * idf.get(term, 1.0) for term in matched)
    return {"score": matched_weight / total_weight, "matched_terms": matched}


def verify_source_relevance(
    atom: Mapping[str, Any],
    passages: Iterable[Mapping[str, Any]],
    *,
    corpus_texts: Iterable[str] | None = None,
    min_passage_score: float = 0.18,
    min_coverage: float = 0.4,
    verify_fn: Callable[[Mapping[str, Any], list[Mapping[str, Any]]], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Decide whether the supplied passages actually support ``atom``.

    Relevance is deliberately separate from provenance: a passage with valid
    ``provenance == "document"`` can still be rejected as irrelevant. Exercise
    and table-of-contents passages may be kept as supplementary evidence but
    cannot be the *sole* evidence for a theoretical objective.
    """
    passages = list(passages)
    terms = atom_query_terms(atom)
    atom_type = str(atom.get("type") or "concept")
    theoretical_objective = atom_type in ("concept", "reading")

    corpus = [normalize_text(text) for text in (corpus_texts or [])]
    if not corpus:
        corpus = [normalize_text(str(p.get("text") or "")) for p in passages]
    idf = _idf(terms, corpus)
    total_weight = sum(terms[term] * idf.get(term, 1.0) for term in terms) or 1.0

    rejected: list[dict[str, Any]] = []
    reasons: list[str] = []
    scored: list[dict[str, Any]] = []

    for passage in passages:
        chunk_id = str(passage.get("chunk_id") or "")
        provenance = passage.get("provenance")
        source_type = passage.get("source_type") or classify_source_type(str(passage.get("text") or ""))
        score_info = score_passage(terms, idf, str(passage.get("text") or ""))
        score = score_info["score"]
        matched = set(score_info["matched_terms"])

        if provenance != "document":
            rejected.append({"chunk_id": chunk_id, "reason": f"provenance:{provenance}"})
            continue
        quality = (passage.get("extraction_metadata") or {}).get("quality_status")
        if quality == "failed":
            rejected.append({"chunk_id": chunk_id, "reason": "extraction_failed"})
            continue
        if source_type == "toc_entry":
            rejected.append({"chunk_id": chunk_id, "reason": "toc_entry"})
            continue
        if score < min_passage_score:
            rejected.append({"chunk_id": chunk_id, "reason": f"low_relevance:{score:.2f}"})
            continue

        supplementary = source_type == "exercise" and theoretical_objective
        scored.append({
            "chunk_id": chunk_id,
            "score": round(score, 4),
            "source_type": source_type,
            "supplementary": supplementary,
            "matched_terms": sorted(matched),
        })

    # Exercise passages may supplement a theoretical explanation but can never
    # stand alone as the sole evidence for a theoretical objective.
    if any(not item["supplementary"] for item in scored):
        accepted = scored
    else:
        accepted = []
        for item in scored:
            rejected.append({"chunk_id": item["chunk_id"], "reason": "exercise_only"})

    covered: set[str] = set()
    theoretical_covered: set[str] = set()
    for item in accepted:
        covered.update(item["matched_terms"])
        if not item["supplementary"]:
            theoretical_covered.update(item["matched_terms"])

    coverage = sum(terms[term] * idf.get(term, 1.0) for term in covered) / total_weight
    theoretical_coverage = sum(
        terms[term] * idf.get(term, 1.0) for term in theoretical_covered
    ) / total_weight

    if not terms:
        status = "unverified"
        reasons.append("atom has no concept terms to verify against")
    elif not theoretical_covered:
        status = "insufficient"
        reasons.append("no theoretical passage supports the learning objective")
    elif theoretical_coverage >= min_coverage:
        status = "verified"
    else:
        status = "unverified"
        reasons.append(f"theoretical coverage {theoretical_coverage:.2f} below {min_coverage:.2f}")

    result = {
        "status": status,
        "coverage": round(coverage, 4),
        "theoretical_coverage": round(theoretical_coverage, 4),
        "accepted_chunk_ids": [item["chunk_id"] for item in accepted],
        "accepted": accepted,
        "rejected": rejected,
        "reasons": reasons,
        "snapshot_version": SOURCE_SNAPSHOT_VERSION,
    }

    if verify_fn is not None:
        verdict = verify_fn(atom, passages) or {}
        if verdict.get("status") in SOURCE_COVERAGE_STATUSES:
            # A custom verifier may downgrade but never promote above the
            # deterministic provenance/relevance result.
            order = {
                "insufficient": 0,
                "unverified": 1,
                "semantically_verified": 2,
                "verified": 2,
            }
            if order[verdict["status"]] < order[result["status"]]:
                result["status"] = verdict["status"]
        for reason in verdict.get("reasons") or []:
            result["reasons"].append(str(reason))
    return result


# ----------------------------- learning-objective support -----------------------------

_SUPPORT_STATUSES = ("supported", "partial", "unsupported")
_COMPONENT_SPLIT_RE = re.compile(r"[.;،؛!?]|\s+و\s+|\s+and\s+", re.IGNORECASE)


def objective_components(atom: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Deterministically split the learning objective into verifiable components.

    Each component carries the concept terms it mentions so support can be
    assessed per component instead of relying on one aggregate keyword score.
    Falls back to the title/summary when the objective is empty.
    """
    source = str(atom.get("learning_objective") or "").strip()
    if not source:
        source = " ".join(
            str(atom.get(key) or "").strip()
            for key in ("title", "summary")
            if str(atom.get(key) or "").strip()
        )
    components: list[dict[str, Any]] = []
    seen: set[str] = set()
    for segment in _COMPONENT_SPLIT_RE.split(source):
        segment = " ".join(segment.split()).strip(" -:،؛.,")
        if not segment:
            continue
        terms = _tokenize(segment)
        if not terms:
            continue
        key = " ".join(terms)
        if key in seen:
            continue
        seen.add(key)
        components.append({
            "component_id": f"c{len(components) + 1}",
            "component": segment,
            "terms": terms,
        })
    if not components:
        terms = _tokenize(source)
        if terms:
            components.append({"component_id": "c1", "component": source, "terms": terms})
    return components


def component_support(components: Iterable[Mapping[str, Any]],
                      passages: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic per-component support using the accepted passages."""
    passage_texts = [
        (str(passage.get("chunk_id") or ""), normalize_text(str(passage.get("text") or "")))
        for passage in passages
    ]
    results: list[dict[str, Any]] = []
    for component in components:
        terms = [str(term) for term in (component.get("terms") or [])]
        if not terms:
            continue
        matched: set[str] = set()
        supporting: set[str] = set()
        for term in terms:
            for chunk_id, text in passage_texts:
                if _term_in_text(term, text):
                    matched.add(term)
                    supporting.add(chunk_id)
                    break
        ratio = len(matched) / len(set(terms))
        if ratio >= 1.0:
            status = "supported"
        elif ratio > 0:
            status = "partial"
        else:
            status = "unsupported"
        results.append({
            "component_id": str(component.get("component_id") or ""),
            "component": str(component.get("component") or ""),
            "status": status,
            "coverage": round(ratio, 4),
            "matched_terms": sorted(matched),
            "supporting_chunk_ids": sorted(supporting),
        })
    return results


def _extraction_quality_summary(passages: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    counts = {status: 0 for status in EXTRACTION_QUALITY_STATUSES}
    degraded_ids: list[str] = []
    for passage in passages:
        status = (passage.get("extraction_metadata") or {}).get("quality_status")
        if status not in counts:
            status = "unknown"
        counts[status] += 1
        if status in ("degraded", "failed"):
            degraded_ids.append(str(passage.get("chunk_id") or ""))
    return {
        "counts": counts,
        "degraded_chunk_ids": degraded_ids,
        "has_degraded_extraction": bool(degraded_ids),
    }


def _normalize_quote(value: Any) -> str:
    return " ".join(normalize_text(str(value or "")).split())


def _evidence_entries(raw_evidence: Any) -> list[tuple[str | None, str]]:
    """Normalise evidence quotes from strings or ``{chunk_id, quote}`` objects."""
    entries: list[tuple[str | None, str]] = []
    for entry in raw_evidence or []:
        if isinstance(entry, Mapping):
            quote = str(entry.get("quote") or entry.get("text") or entry.get("evidence") or "").strip()
            chunk_id = entry.get("chunk_id")
            if quote:
                entries.append((str(chunk_id) if chunk_id else None, quote))
        elif str(entry).strip():
            entries.append((None, str(entry).strip()))
    return entries


def _match_component(item: Mapping[str, Any],
                     expected: list[Mapping[str, Any]]) -> tuple[str | None, str | None]:
    """Resolve a semantic component verdict to an expected ``component_id``.

    A stable ``component_id`` always wins. Display text is only used as a
    fallback when the verifier omitted the id, and only when it resolves
    unambiguously.
    """
    expected_ids = {str(component.get("component_id") or "") for component in expected}
    raw_id = item.get("component_id")
    if raw_id is not None and str(raw_id).strip():
        candidate = str(raw_id).strip()
        if candidate in expected_ids:
            return candidate, None
        return None, f"unknown_component_id:{candidate}"

    raw_text = _normalize_quote(item.get("component"))
    if not raw_text:
        return None, "missing_component_identifier"
    exact = [
        str(component.get("component_id") or "")
        for component in expected
        if _normalize_quote(component.get("component")) == raw_text
    ]
    if len(exact) == 1:
        return exact[0], None
    if len(exact) > 1:
        return None, f"ambiguous_component:{raw_text[:40]}"
    contained = [
        str(component.get("component_id") or "")
        for component in expected
        if _normalize_quote(component.get("component")) in raw_text
        or raw_text in _normalize_quote(component.get("component"))
    ]
    if len(contained) == 1:
        return contained[0], None
    return None, f"unknown_component:{raw_text[:40]}"


def _validate_semantic_verdict(raw: Mapping[str, Any],
                               accepted_passages: list[Mapping[str, Any]],
                               components: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Validate an LLM/semantic verdict against the real passages.

    The model may only cite passages we actually retrieved, and a component can
    only be ``supported`` when at least one cited passage contains a verifiable
    quote (evidence). Fabricated chunk ids or quotes are dropped, never trusted.

    Every expected objective component must receive exactly one valid verdict.
    Missing, duplicate, unknown or malformed components are recorded and force
    the overall status below ``supported`` — an incomplete response can never
    produce a fully supported result.
    """
    by_id = {str(passage.get("chunk_id") or ""): passage for passage in accepted_passages}
    passage_norm = {chunk_id: _normalize_quote(passage.get("text"))
                    for chunk_id, passage in by_id.items()}
    expected_ids = [str(component.get("component_id") or "") for component in components]
    raw_components = raw.get("components")
    if not isinstance(raw_components, list) or not raw_components:
        return {
            "status": "unavailable",
            "components": [],
            "notes": "semantic verifier returned no components",
            "fabricated_chunk_ids": [],
            "complete": False,
            "missing_component_ids": expected_ids,
            "unknown_component_ids": [],
            "duplicate_component_ids": [],
            "issues": ["no components returned"],
        }

    validated_by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    fabricated: list[str] = []
    issues: list[str] = []
    unknown_ids: list[str] = []
    duplicate_ids: list[str] = []
    for index, item in enumerate(raw_components):
        if not isinstance(item, Mapping):
            issues.append(f"malformed_component:{index}")
            continue
        component_id, issue = _match_component(item, components)
        if issue:
            issues.append(issue)
            if issue.startswith("unknown_component_id:"):
                unknown_ids.append(issue.split(":", 1)[1])
            continue
        if component_id in validated_by_id:
            duplicate_ids.append(component_id)
            issues.append(f"duplicate_component_id:{component_id}")
            continue

        raw_status = item.get("status")
        if raw_status in _SUPPORT_STATUSES:
            claimed = raw_status
        else:
            claimed = "unsupported"
            issues.append(f"malformed_status:{component_id}")

        raw_cited = item.get("supporting_chunk_ids")
        if raw_cited is None:
            cited: list[str] = []
        elif isinstance(raw_cited, (list, tuple)):
            cited = [str(chunk_id) for chunk_id in raw_cited]
        else:
            cited = []
            issues.append(f"malformed_supporting_chunk_ids:{component_id}")
        evidence_entries = _evidence_entries(item.get("evidence"))
        for chunk_id, _ in evidence_entries:
            if chunk_id:
                cited.append(chunk_id)
        surviving = [chunk_id for chunk_id in dict.fromkeys(cited) if chunk_id in by_id]
        fabricated.extend(chunk_id for chunk_id in cited if chunk_id not in by_id)
        verified_evidence: list[str] = []
        for chunk_id, quote in evidence_entries:
            normalized_quote = _normalize_quote(quote)
            if len(normalized_quote) < 8:
                continue
            if chunk_id is not None:
                # A cited chunk id must be a real retrieved passage. Never remap
                # a fabricated id onto some other passage.
                candidate_ids = [chunk_id] if chunk_id in by_id else []
            else:
                candidate_ids = surviving
            if any(normalized_quote in passage_norm[candidate] for candidate in candidate_ids):
                verified_evidence.append(quote)
        if not surviving:
            status = "unsupported"
        elif claimed == "supported" and not verified_evidence:
            status = "partial"
        else:
            status = claimed
        validated_by_id[component_id] = {
            "component_id": component_id,
            "component": str(item.get("component") or ""),
            "status": status,
            "supporting_chunk_ids": surviving,
            "evidence": verified_evidence,
        }
        order.append(component_id)

    validated = [validated_by_id[component_id] for component_id in order]
    missing = [component_id for component_id in expected_ids if component_id not in validated_by_id]
    if missing:
        issues.append("missing_components:" + ",".join(missing))
    if not validated:
        return {
            "status": "unavailable",
            "components": [],
            "notes": "semantic verifier produced no usable components",
            "fabricated_chunk_ids": sorted(set(fabricated)),
            "complete": False,
            "missing_component_ids": missing,
            "unknown_component_ids": sorted(set(unknown_ids)),
            "duplicate_component_ids": sorted(set(duplicate_ids)),
            "issues": issues,
        }

    malformed = any(
        issue.startswith((
            "malformed_", "ambiguous_", "unknown_component:",
            "missing_component_identifier",
        ))
        for issue in issues
    )
    complete = not missing and not duplicate_ids and not unknown_ids and not malformed
    statuses = [item["status"] for item in validated]
    if complete and all(status == "supported" for status in statuses):
        overall = "supported"
    elif any(status in ("supported", "partial") for status in statuses):
        overall = "partial"
    else:
        overall = "insufficient"
    return {
        "status": overall,
        "components": validated,
        "notes": str(raw.get("notes") or ""),
        "fabricated_chunk_ids": sorted(set(fabricated)),
        "complete": complete,
        "missing_component_ids": missing,
        "unknown_component_ids": sorted(set(unknown_ids)),
        "duplicate_component_ids": sorted(set(duplicate_ids)),
        "issues": issues,
    }


def _accepted_passages_have_hard_issue(accepted_passages: list[Mapping[str, Any]],
                                       relevance: Mapping[str, Any]) -> bool:
    """True when an *accepted* passage carries a condition semantics cannot cure.

    Rejected candidates elsewhere in the pool are irrelevant here: the semantic
    verifier only ever sees accepted passages, so an unrelated rejected TOC or
    exercise chunk must not block a legitimate upgrade.
    """
    supplementary_ids = {
        str(item.get("chunk_id") or "")
        for item in relevance.get("accepted") or []
        if item.get("supplementary")
    }
    accepted_ids = {str(passage.get("chunk_id") or "") for passage in accepted_passages}
    if accepted_ids and accepted_ids <= supplementary_ids:
        return True  # exercise-only evidence for a theoretical objective
    for passage in accepted_passages:
        if passage.get("provenance") != "document":
            return True
        if (passage.get("extraction_metadata") or {}).get("quality_status") == "failed":
            return True
        if str(passage.get("source_type") or "") == "toc_entry":
            return True
    return False


def _semantic_cites_theoretical(semantic: Mapping[str, Any],
                                theoretical_ids: set[str]) -> bool:
    """True when at least one supported/partial component cites a theoretical passage."""
    if not theoretical_ids:
        return False
    for component in semantic.get("components") or []:
        if component.get("status") not in ("supported", "partial"):
            continue
        if set(component.get("supporting_chunk_ids") or []) & theoretical_ids:
            return True
    return False


def assess_objective_support(
    atom: Mapping[str, Any],
    passages: Iterable[Mapping[str, Any]],
    *,
    corpus_texts: Iterable[str] | None = None,
    semantic_verifier: Callable[
        [Mapping[str, Any], list[Mapping[str, Any]], list[dict[str, Any]]], Mapping[str, Any]
    ] | None = None,
    min_passage_score: float = 0.18,
    min_coverage: float = 0.4,
) -> dict[str, Any]:
    """Combine deterministic retrieval relevance with learning-objective support.

    Two separate questions are answered:

    * retrieval relevance — is the passage related to the atom? (deterministic)
    * learning-objective support — does it actually teach the objective? (per
      component, optionally confirmed by a semantic verifier)

    The semantic verifier can never promote a passage the deterministic
    provenance/relevance gate rejected, and a failing/unavailable verifier fails
    closed. It may *downgrade* a deterministic ``verified`` result, and it may
    *upgrade* a deterministic ``unverified`` result (lexical coverage below the
    threshold only) to ``semantically_verified`` when every objective component
    is independently confirmed with validated quotes and no hard rejection
    exists. An ``insufficient`` relevance result is never upgraded.
    """
    passages = list(passages)
    relevance = verify_source_relevance(
        atom, passages, corpus_texts=corpus_texts,
        min_passage_score=min_passage_score, min_coverage=min_coverage,
    )
    accepted_ids = set(relevance["accepted_chunk_ids"])
    accepted_passages = [
        passage for passage in passages
        if str(passage.get("chunk_id") or "") in accepted_ids
    ]

    components = objective_components(atom)
    deterministic_components = component_support(components, accepted_passages)
    extraction_quality = _extraction_quality_summary(accepted_passages)

    semantic: dict[str, Any] = {"status": "not_run", "components": [], "notes": ""}
    support_method = "deterministic"
    # Only spend a semantic call where it can change the verdict: the
    # deterministic gate already rejected the rest.
    if semantic_verifier is not None and accepted_passages and relevance["status"] != "insufficient":
        support_method = "semantic"
        try:
            raw = semantic_verifier(atom, accepted_passages, components) or {}
        except Exception as exc:  # timeout, malformed response, provider error
            raw = None
            semantic = {
                "status": "unavailable",
                "components": [],
                "notes": f"semantic verifier failed: {type(exc).__name__}",
            }
        if raw is not None:
            semantic = _validate_semantic_verdict(raw, accepted_passages, components)

    reasons = list(relevance["reasons"])
    deterministic_status = relevance["status"]
    semantic_status = semantic["status"]
    semantic_upgrade = False
    hard_issue = _accepted_passages_have_hard_issue(accepted_passages, relevance)
    theoretical_ids = {
        str(item.get("chunk_id") or "")
        for item in relevance["accepted"]
        if not item.get("supplementary")
    }

    if deterministic_status == "insufficient":
        status = "insufficient"
    elif support_method == "deterministic":
        status = deterministic_status
    elif semantic_status == "unavailable":
        status = "unverified"
        reasons.append("semantic support verification unavailable")
    elif semantic_status == "supported":
        cites_theoretical = _semantic_cites_theoretical(semantic, theoretical_ids)
        if not cites_theoretical:
            status = "unverified"
            reasons.append("semantic verification cites no theoretical passage")
        elif deterministic_status == "verified":
            status = "verified"
        elif (
            deterministic_status == "unverified"
            and semantic.get("complete")
            and not hard_issue
            and accepted_passages
            and extraction_quality["counts"]["failed"] == 0
        ):
            status = "semantically_verified"
            semantic_upgrade = True
            reasons.append("semantic verification confirmed all objective components")
        else:
            status = "unverified"
    elif semantic_status == "partial":
        status = "unverified"
        reasons.append("learning objective only partially supported")
    else:
        status = "insufficient"
        reasons.append("learning objective not supported by the selected passages")

    return {
        "status": status,
        "deterministic_status": deterministic_status,
        "semantic_status": semantic_status,
        "semantic_upgrade": semantic_upgrade,
        "coverage": relevance["coverage"],
        "theoretical_coverage": relevance["theoretical_coverage"],
        "accepted_chunk_ids": relevance["accepted_chunk_ids"],
        "accepted": relevance["accepted"],
        "rejected": relevance["rejected"],
        "reasons": reasons,
        "components": semantic["components"] or deterministic_components,
        "deterministic_components": deterministic_components,
        "semantic": semantic,
        "support_method": support_method,
        "extraction_quality": extraction_quality,
        "snapshot_version": SOURCE_SNAPSHOT_VERSION,
    }
