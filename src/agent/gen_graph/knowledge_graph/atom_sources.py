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

SOURCE_COVERAGE_STATUSES = ("verified", "unverified", "insufficient")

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


def _invalid_char_ratio(text: str) -> float:
    visible = [char for char in text if not char.isspace()]
    if not visible:
        return 0.0
    invalid = sum(
        char == "\ufffd" or unicodedata.category(char) in {"Co", "Cc"}
        for char in visible
    )
    return invalid / len(visible)


def _presentation_form_ratio(text: str) -> float:
    visible = [char for char in text if not char.isspace()]
    if not visible:
        return 0.0
    forms = sum(1 for char in visible if "\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff")
    return forms / len(visible)


def extraction_metadata(text: str, *, extractor: str | None = None) -> dict[str, Any]:
    """Preserve extraction-quality information so unreliable text can be flagged.

    This does not attempt OCR or re-extraction; it records observable signals
    (replacement/control characters, Arabic presentation forms) that a caller
    can use to flag or down-rank corrupted passages.
    """
    source = text or ""
    invalid = _invalid_char_ratio(source)
    presentation = _presentation_form_ratio(source)
    if invalid >= 0.05 or source.count("\ufffd") >= 3:
        quality = "unreliable"
    elif invalid > 0 or presentation > 0:
        quality = "degraded"
    else:
        quality = "ok"
    return {
        "extractor": extractor or os.getenv("GRAPH_PDF_EXTRACTOR", "pypdf").strip().lower() or "pypdf",
        "quality_status": quality,
        "invalid_char_ratio": round(invalid, 4),
        "presentation_form_ratio": round(presentation, 4),
        "char_count": len(source),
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

    chunk_id = str(chunk.get("chunk_id") or "")
    doc_id = infer_document_id(chunk, document_id)
    provenance = _normalize_provenance(chunk.get("provenance"), chunk_id, doc_id)
    if provenance == "graph_metadata":
        # Graph metadata is not textbook evidence and has no real page number.
        page_number = None

    source_type = chunk.get("source_type")
    if source_type not in SOURCE_TYPES:
        source_type = classify_source_type(text)

    extraction = chunk.get("extraction_metadata")
    if not isinstance(extraction, dict):
        extraction = extraction_metadata(text)

    return {
        "chunk_id": chunk_id,
        "document_id": doc_id,
        "text": text,
        "page_number": page_number,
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
            order = {"insufficient": 0, "unverified": 1, "verified": 2}
            if order[verdict["status"]] < order[result["status"]]:
                result["status"] = verdict["status"]
        for reason in verdict.get("reasons") or []:
            result["reasons"].append(str(reason))
    return result
