"""Extract PDF text with page-level extraction-quality diagnostics.

Text extraction quality is assessed at the point where the PDF fonts and
content streams are still available, then carried forward as metadata. A page
whose text looks clean at the character level can still be corrupted when the
PDF font's ToUnicode CMap is incomplete, so the primary signal is the ratio of
drawn glyphs that have no Unicode mapping (``unmapped_glyph_ratio``).

Optional Tesseract OCR is configurable (``GRAPH_PDF_OCR=off|auto|always``) and
its provenance (engine, version, language, dpi) is recorded separately from the
native text layer so OCR output is never silently mixed with native extraction.
"""
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import warnings
from pathlib import Path

from knowledge_graph.sources.atom_sources import (
    NUL_CHAR_DEGRADED_THRESHOLD,
    UNMAPPED_GLYPH_DEGRADED_THRESHOLD,
    effective_unmapped_glyph_ratio,
    extraction_metadata,
    parse_page_number,
)


_PAGE_NUMBER_LINE_RE = re.compile(r"^\s*([0-9\u06f0-\u06f9\u0660-\u0669]{1,4})\s*$")


def _normalize_presentation_forms(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", char)
                   if "\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff"
                   else char for char in text)


def detect_printed_page_number(text: str) -> int | None:
    """Best-effort printed page number from an isolated leading/trailing line.

    Returns ``None`` unless a page has a clearly isolated page-number line, so
    we never invent a printed number from running headers or body text.
    """
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return None
    for line in (lines[0], lines[-1]):
        match = _PAGE_NUMBER_LINE_RE.match(line)
        if match:
            return parse_page_number(match.group(1))
    return None


def _extractor_version(extractor: str) -> str:
    if extractor == "pypdf":
        try:
            import pypdf
            return str(getattr(pypdf, "__version__", "unknown"))
        except Exception:
            return "unknown"
    if extractor == "poppler":
        try:
            result = subprocess.run(["pdftotext", "-v"], capture_output=True, timeout=30)
            output = (result.stderr or result.stdout).decode("utf-8", "ignore")
            return output.splitlines()[0].strip() if output.strip() else "unknown"
        except Exception:
            return "unknown"
    return "unknown"


_TESSERACT_VERSION: str | None = None


def _tesseract_version() -> str:
    global _TESSERACT_VERSION
    if _TESSERACT_VERSION is not None:
        return _TESSERACT_VERSION
    try:
        result = subprocess.run(["tesseract", "--version"], check=True, capture_output=True, timeout=30)
        _TESSERACT_VERSION = result.stdout.decode("utf-8", "ignore").splitlines()[0].strip()
    except Exception:
        _TESSERACT_VERSION = "unknown"
    return _TESSERACT_VERSION


def _glyph_coverage(page, reader) -> dict | None:
    """Count drawn glyphs whose code has no Unicode mapping (ToUnicode coverage).

    All ratios use *drawn glyphs* as the denominator:

    * ``unmapped_glyph_ratio`` — aggregate across every font.
    * ``type0_unmapped_glyph_ratio`` — composite (Type0/Identity-H) fonts only.
    * ``simple_unmapped_glyph_ratio`` — simple (Type1/TrueType) fonts only.

    Simple fonts map every byte through their encoding (e.g. WinAnsi), so their
    glyphs are almost always "mapped"; mixing them into the aggregate dilutes
    the Type0 signal that actually corrupts Persian text. Both views are kept
    so callers can pick the right one.

    Returns ``None`` when the content stream cannot be analysed, so callers can
    record ``unknown`` instead of inventing a clean verdict.
    """
    try:
        from pypdf._cmap import get_encoding
        from pypdf.generic import ContentStream
    except Exception:
        return None
    try:
        resources = page.get("/Resources") or {}
        fonts = resources.get("/Font") or {}
        font_maps: dict = {}
        for name, ref in fonts.items():
            try:
                font = ref.get_object()
                encoding, mapping = get_encoding(font)
            except Exception:
                font_maps[name] = None
                continue
            two_byte = font.get("/Subtype") == "/Type0" or (
                isinstance(encoding, str) and "Identity" in encoding
            )
            if isinstance(encoding, dict):
                # Simple fonts (Type1/TrueType) map codes through their
                # encoding (e.g. WinAnsi) as well as any ToUnicode CMap.
                mapped = {chr(code) for code in encoding.keys()} | set(mapping.keys())
            else:
                # Composite (Type0/Identity-H) fonts rely on the ToUnicode CMap;
                # an incomplete CMap is exactly what corrupts Persian text.
                mapped = set(mapping.keys())
            font_maps[name] = (two_byte, mapped)
        content = page.get_contents()
        if content is None:
            return None
        stream = ContentStream(content, reader)
    except Exception:
        return None

    total = 0
    unmapped = 0
    type0_total = 0
    type0_unmapped = 0
    simple_total = 0
    simple_unmapped = 0
    current_font = None

    def _bytes(value) -> bytes:
        if hasattr(value, "original_bytes"):
            return value.original_bytes
        if isinstance(value, str):
            return value.encode("latin-1", "ignore")
        return bytes(value)

    def _count(data: bytes) -> None:
        nonlocal total, unmapped, type0_total, type0_unmapped, simple_total, simple_unmapped
        info = font_maps.get(current_font)
        if not info:
            return
        two_byte, mapped = info
        if two_byte:
            for index in range(0, len(data) - 1, 2):
                code = (data[index] << 8) | data[index + 1]
                total += 1
                type0_total += 1
                if chr(code) not in mapped:
                    unmapped += 1
                    type0_unmapped += 1
        else:
            for byte in data:
                total += 1
                simple_total += 1
                if chr(byte) not in mapped:
                    unmapped += 1
                    simple_unmapped += 1

    try:
        for operands, operator in stream.operations:
            if operator == b"Tf":
                current_font = operands[0]
            elif operator in (b"Tj", b"'", b'"'):
                _count(_bytes(operands[-1]))
            elif operator == b"TJ":
                for element in operands[0]:
                    if isinstance(element, (int, float)):
                        continue
                    _count(_bytes(element))
    except Exception:
        return None

    if total == 0:
        return None

    def _ratio(numerator: int, denominator: int) -> float | None:
        return numerator / denominator if denominator else None

    return {
        "total_glyphs": total,
        "unmapped_glyphs": unmapped,
        "unmapped_glyph_ratio": _ratio(unmapped, total),
        "type0_total_glyphs": type0_total,
        "type0_unmapped_glyphs": type0_unmapped,
        "type0_unmapped_glyph_ratio": _ratio(type0_unmapped, type0_total),
        "simple_total_glyphs": simple_total,
        "simple_unmapped_glyphs": simple_unmapped,
        "simple_unmapped_glyph_ratio": _ratio(simple_unmapped, simple_total),
    }


def _poppler_text(pdf_path: Path, page_index: int) -> str:
    try:
        result = subprocess.run(["pdftotext", "-f", str(page_index + 1), "-l", str(page_index + 1),
                                 "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
                                check=True, capture_output=True, timeout=120)
        return result.stdout.decode("utf-8").rstrip("\f")
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise RuntimeError("PDF extraction failed; install Poppler's pdftotext or use GRAPH_PDF_EXTRACTOR=pypdf.") from exc


def _ocr_page(pdf_path: Path, page_index: int) -> tuple[str, dict]:
    lang = os.getenv("GRAPH_OCR_LANG", "fas+eng")
    dpi = 300
    try:
        with tempfile.TemporaryDirectory(prefix="graph-ocr-") as directory:
            image = str(Path(directory) / "page")
            subprocess.run(["pdftoppm", "-f", str(page_index + 1), "-l", str(page_index + 1),
                            "-r", str(dpi), "-png", "-singlefile", str(pdf_path), image],
                           check=True, capture_output=True, timeout=120)
            result = subprocess.run(["tesseract", image + ".png", "stdout", "-l", lang],
                                    check=True, capture_output=True, timeout=120)
            text = result.stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise RuntimeError("PDF OCR failed; install pdftoppm, Tesseract and its configured language data (default fas+eng).") from exc
    return text, {
        "engine": "tesseract",
        "version": _tesseract_version(),
        "lang": lang,
        "dpi": dpi,
        "renderer": "pdftoppm",
    }


def _needs_ocr(metadata: dict) -> bool:
    """Only attempt OCR for actual corruption, not merely short/clean text."""
    if metadata.get("quality_status") == "failed":
        return True
    if metadata.get("quality_status") == "degraded":
        unmapped = effective_unmapped_glyph_ratio(
            metadata.get("unmapped_glyph_ratio"),
            metadata.get("type0_unmapped_glyph_ratio"),
        )
        return (
            (metadata.get("invalid_char_ratio") or 0) > 0
            or (unmapped or 0) >= UNMAPPED_GLYPH_DEGRADED_THRESHOLD
            or (metadata.get("nul_char_ratio") or 0) >= NUL_CHAR_DEGRADED_THRESHOLD
        )
    return False


def extract_page(page, pdf_path: Path, page_index: int, *, reader=None) -> tuple[str, dict]:
    """Extract one page and its extraction-quality metadata.

    Returns ``(text, metadata)`` where ``metadata`` records the extractor, the
    ToUnicode coverage signal, character signals, printed page number and (when
    used) OCR provenance.
    """
    extractor = os.getenv("GRAPH_PDF_EXTRACTOR", "pypdf").strip().lower()
    if extractor not in {"pypdf", "poppler"}:
        raise ValueError("GRAPH_PDF_EXTRACTOR must be pypdf or poppler")
    mode = os.getenv("GRAPH_PDF_OCR", "off").strip().lower()
    if mode not in {"off", "auto", "always"}:
        raise ValueError("GRAPH_PDF_OCR must be off, auto, or always")

    native_text = ""
    if mode != "always":
        native_text = (_poppler_text(pdf_path, page_index) if extractor == "poppler"
                       else (page.extract_text() or ""))
    # Keep the original (pre-normalization) text so presentation-form statistics
    # reflect the PDF extraction rather than the normalized downstream text.
    original_text = native_text
    normalized_native = _normalize_presentation_forms(native_text)

    coverage = None
    if extractor == "pypdf" and mode != "always" and reader is not None:
        coverage = _glyph_coverage(page, reader)

    text = normalized_native
    text_origin = "native" if native_text.strip() else "none"
    ocr_info = None

    preliminary = extraction_metadata(
        normalized_native, extractor=extractor, coverage=coverage,
        raw_text=original_text, page_index=page_index + 1,
    )
    needs_ocr = mode == "always" or (mode == "auto" and _needs_ocr(preliminary))
    if needs_ocr:
        try:
            ocr_text, ocr_meta = _ocr_page(pdf_path, page_index)
        except RuntimeError:
            if mode == "always":
                raise
            warnings.warn(
                f"PDF page {page_index + 1}: OCR failed; retaining the original text layer.",
                stacklevel=2,
            )
            ocr_text, ocr_meta = "", None
        if ocr_text.strip():
            text = _normalize_presentation_forms(ocr_text)
            original_text = ocr_text
            ocr_info = ocr_meta
            text_origin = "ocr"
            # OCR text has no PDF glyph mapping, so the ToUnicode signal does
            # not apply; quality is judged from the OCR text itself.
            coverage = None
        elif mode == "auto" and native_text.strip():
            warnings.warn(
                f"PDF page {page_index + 1}: OCR produced no usable text; retaining the original text layer.",
                stacklevel=2,
            )

    metadata = extraction_metadata(
        text, extractor=extractor, coverage=coverage,
        page_index=page_index + 1,
        printed_page_number=detect_printed_page_number(text),
        ocr=ocr_info,
        raw_text=original_text,
    )
    metadata["text_origin"] = text_origin
    metadata["native_text_available"] = bool(native_text.strip())
    metadata["extractor_version"] = _extractor_version(extractor)
    if metadata["quality_status"] in {"degraded", "failed"} and text.strip():
        warnings.warn(
            f"PDF page {page_index + 1}: extraction quality {metadata['quality_status']} "
            f"(unmapped_glyph_ratio={metadata['unmapped_glyph_ratio']}, "
            f"type0_unmapped_glyph_ratio={metadata['type0_unmapped_glyph_ratio']}); inspect the text "
            "or try GRAPH_PDF_OCR=auto.",
            stacklevel=2,
        )
    return text, metadata


def page_text(page, pdf_path: Path, page_index: int) -> str:
    """Return just the extracted page text (see ``extract_page`` for metadata)."""
    return extract_page(page, pdf_path, page_index)[0]


def main() -> None:
    import argparse
    from pypdf import PdfReader

    parser = argparse.ArgumentParser(description="Print extracted PDF pages for inspection.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--page", type=int, default=1, help="One-based page number")
    args = parser.parse_args()
    reader = PdfReader(str(args.pdf))
    if not 1 <= args.page <= len(reader.pages):
        parser.error(f"page must be between 1 and {len(reader.pages)}")
    sys.stdout.write(page_text(reader.pages[args.page - 1], args.pdf, args.page - 1))


if __name__ == "__main__":
    main()
