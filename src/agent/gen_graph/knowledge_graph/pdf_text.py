"""Extract PDF text, optionally falling back to Tesseract OCR."""
import os
import subprocess
import sys
import tempfile
import unicodedata
import warnings
from pathlib import Path


def _normalize_presentation_forms(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", char)
                   if "\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff"
                   else char for char in text)


def _text_problem(text: str) -> str | None:
    visible = [char for char in text if not char.isspace()]
    if not visible:
        return "no extractable text"
    invalid = sum(char == "\ufffd" or unicodedata.category(char) in {"Co", "Cc"} for char in visible)
    if invalid >= 3 and invalid / len(visible) >= 0.05:
        return "many replacement, control, or private-use characters"
    return None


def _poppler_text(pdf_path: Path, page_index: int) -> str:
    try:
        result = subprocess.run(["pdftotext", "-f", str(page_index + 1), "-l", str(page_index + 1),
                                 "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
                                check=True, capture_output=True, timeout=120)
        return result.stdout.decode("utf-8").rstrip("\f")
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise RuntimeError("PDF extraction failed; install Poppler's pdftotext or use GRAPH_PDF_EXTRACTOR=pypdf.") from exc


def page_text(page, pdf_path: Path, page_index: int) -> str:
    extractor = os.getenv("GRAPH_PDF_EXTRACTOR", "pypdf").strip().lower()
    if extractor not in {"pypdf", "poppler"}:
        raise ValueError("GRAPH_PDF_EXTRACTOR must be pypdf or poppler")
    mode = os.getenv("GRAPH_PDF_OCR", "off").strip().lower()
    if mode not in {"off", "auto", "always"}:
        raise ValueError("GRAPH_PDF_OCR must be off, auto, or always")
    text = "" if mode == "always" else (_poppler_text(pdf_path, page_index) if extractor == "poppler" else page.extract_text() or "")
    text = _normalize_presentation_forms(text)
    problem = _text_problem(text)
    if mode == "off" or (mode == "auto" and not problem):
        if problem and text.strip():
            warnings.warn(f"PDF page {page_index + 1}: {problem}; inspect the text or try GRAPH_PDF_OCR=auto.", stacklevel=2)
        return text
    try:
        with tempfile.TemporaryDirectory(prefix="graph-ocr-") as directory:
            image = str(Path(directory) / "page")
            subprocess.run(["pdftoppm", "-f", str(page_index + 1), "-l", str(page_index + 1),
                            "-r", "300", "-png", "-singlefile", str(pdf_path), image],
                           check=True, capture_output=True, timeout=120)
            result = subprocess.run(["tesseract", image + ".png", "stdout", "-l",
                                     os.getenv("GRAPH_OCR_LANG", "fas+eng")],
                                    check=True, capture_output=True, timeout=120)
            ocr_text = _normalize_presentation_forms(result.stdout.decode("utf-8"))
            if mode == "auto" and text.strip() and _text_problem(ocr_text):
                warnings.warn(f"PDF page {page_index + 1}: OCR produced no usable text; retaining the original text layer.", stacklevel=2)
                return text
            return ocr_text
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise RuntimeError("PDF OCR failed; install pdftoppm, Tesseract and its configured language data (default fas+eng).") from exc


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
