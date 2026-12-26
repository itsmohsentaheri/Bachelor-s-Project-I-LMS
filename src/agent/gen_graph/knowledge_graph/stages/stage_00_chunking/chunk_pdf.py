"""Extract overlapping, token-sized chunks from an uploaded PDF.

This stage only parses the document. The backend owns embeddings and PostgreSQL
storage so the agent never opens a database connection while chunking.
"""
from __future__ import annotations

import hashlib
import warnings
from pathlib import Path

import tiktoken
from pypdf import PdfReader
from knowledge_graph.sources.pdf_text import extract_page


DEFAULT_CHUNK_SIZE = 500
DEFAULT_OVERLAP = 50


def document_id(pdf_path: Path) -> str:
    """Return a stable identifier for the exact uploaded PDF."""
    digest = hashlib.sha256()
    with pdf_path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_chunks(
    pdf_path: Path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    progress_callback=None,
) -> list[dict]:
    """Return ``[{chunk_id, page_number, content, token_count}]`` for a PDF."""
    if chunk_size < 1 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk overlap must be non-negative and smaller than chunk size.")

    pdf_path = Path(pdf_path)
    doc_id = document_id(pdf_path)
    reader = PdfReader(str(pdf_path))
    tokenizer = tiktoken.get_encoding("cl100k_base")
    chunks: list[dict] = []

    for page_index, page in enumerate(reader.pages, start=1):
        raw_text, extraction = extract_page(page, pdf_path, page_index - 1, reader=reader)
        text = "\n".join(" ".join(line.split()) for line in raw_text.splitlines()).strip()
        if not text:
            warnings.warn(f"No text extracted from PDF page {page_index}; use GRAPH_PDF_OCR=auto for scanned pages.", stacklevel=2)
            continue
        tokens = tokenizer.encode(text)
        offset = 0
        chunk_number = 0
        while offset < len(tokens):
            end = min(offset + chunk_size, len(tokens))
            while end < len(tokens):
                try:
                    tokenizer.decode_bytes(tokens[offset:end]).decode("utf-8")
                    break
                except UnicodeDecodeError:
                    end += 1
            part = tokens[offset:end]
            if not part:
                continue
            chunk_number += 1
            chunks.append({
                "chunk_id": f"{doc_id[:16]}_p{page_index}_c{chunk_number}",
                "page_number": page_index,
                "page_index": page_index,
                "printed_page_number": extraction.get("printed_page_number"),
                "content": tokenizer.decode(part),
                "token_count": len(part),
                "extraction_metadata": extraction,
            })
            if end == len(tokens):
                break
            offset = max(offset + 1, end - overlap)
            while offset < end:
                try:
                    tokenizer.decode_bytes(tokens[offset:end]).decode("utf-8")
                    break
                except UnicodeDecodeError:
                    offset += 1
        if progress_callback:
            progress_callback(page_index, len(reader.pages), len(chunks))

    return chunks
