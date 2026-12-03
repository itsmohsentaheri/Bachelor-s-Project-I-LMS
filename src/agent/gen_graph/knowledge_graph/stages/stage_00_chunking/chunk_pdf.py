"""Extract overlapping, token-sized chunks from an uploaded PDF.

This stage only parses the document. The backend owns embeddings and PostgreSQL
storage so the agent never opens a database connection while chunking.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import tiktoken
from pypdf import PdfReader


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
    step = chunk_size - overlap
    chunks: list[dict] = []

    for page_index, page in enumerate(reader.pages, start=1):
        text = " ".join((page.extract_text() or "").split())
        if not text:
            continue
        tokens = tokenizer.encode(text)
        for offset in range(0, len(tokens), step):
            part = tokens[offset : offset + chunk_size]
            if not part:
                continue
            chunks.append({
                "chunk_id": f"{doc_id[:16]}_p{page_index}_c{offset // step + 1}",
                "page_number": page_index,
                "content": tokenizer.decode(part),
                "token_count": len(part),
            })
        if progress_callback:
            progress_callback(page_index, len(reader.pages), len(chunks))

    return chunks
