"""Extract PDF text, optionally falling back to Tesseract OCR."""
import os
import subprocess
import tempfile
from pathlib import Path


def page_text(page, pdf_path: Path, page_index: int) -> str:
    text = page.extract_text() or ""
    mode = os.getenv("GRAPH_PDF_OCR", "off").strip().lower()
    if mode not in {"off", "auto", "always"}:
        raise ValueError("GRAPH_PDF_OCR must be off, auto, or always")
    if mode == "off" or (mode == "auto" and text.strip()):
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
            return result.stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("PDF OCR failed; install pdftoppm, Tesseract and its configured language data (default fas+eng).") from exc
