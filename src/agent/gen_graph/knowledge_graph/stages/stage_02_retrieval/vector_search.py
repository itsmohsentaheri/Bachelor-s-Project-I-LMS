"""Cloudflare Workers AI embeddings and pgvector retrieval."""
from __future__ import annotations

import math
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

from knowledge_graph.db.session import SessionLocal
from knowledge_graph.db.models import BookChunk


PROJECT_ROOT = Path(__file__).resolve().parents[6]
load_dotenv(PROJECT_ROOT / ".env")

EMBEDDING_MODEL = os.getenv("CLOUDFLARE_EMBEDDING_MODEL", "@cf/baai/bge-large-en-v1.5").strip()
EMBEDDING_DIM = 1024


def _cloudflare_config() -> tuple[str, str]:
    account_id = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or os.getenv("AGENT_CLOUDFLARE_ACCOUNT_ID") or "").strip()
    token = (os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or "").strip()
    if not account_id or not token:
        raise RuntimeError(
            "Cloudflare embeddings need CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_AUTH_TOKEN "
            "(or CLOUDFLARE_API_TOKEN) in the project .env."
        )
    return account_id, token


def embed_many(texts: list[str]) -> list[list[float]]:
    """Embed texts using the configured Cloudflare Workers AI model.

    The BGE model returns 1024-dimensional vectors. CLS pooling matches the
    BGE sentence-transformer configuration used by earlier local embeddings;
    vectors are normalized to preserve cosine-similarity retrieval behavior.
    """
    if not isinstance(texts, list) or not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("Provide a non-empty list of non-blank texts to embed.")
    account_id, token = _cloudflare_config()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{EMBEDDING_MODEL}"
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json={"text": texts, "pooling": "cls"},
            timeout=(10, 120),
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        detail = ""
        if exc.response is not None:
            try:
                detail = str(exc.response.json().get("errors", [{}])[0].get("message", ""))
            except (ValueError, AttributeError, IndexError):
                detail = ""
        raise RuntimeError(f"Cloudflare embedding request failed: {(detail or str(exc))[:300]}") from exc
    except ValueError as exc:
        raise RuntimeError("Cloudflare returned an invalid JSON response for embeddings.") from exc

    result = payload.get("result") if isinstance(payload, dict) else None
    vectors = result.get("data") if isinstance(result, dict) else None
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise RuntimeError("Cloudflare returned an unexpected embedding response; expected one vector per text.")

    normalized: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIM:
            raise RuntimeError(f"Cloudflare returned an embedding with an unexpected size; expected {EMBEDDING_DIM} dimensions.")
        values = [float(value) for value in vector]
        magnitude = math.sqrt(sum(value * value for value in values))
        if not magnitude:
            raise RuntimeError("Cloudflare returned an empty embedding vector.")
        normalized.append([value / magnitude for value in values])
    return normalized


def embed(text: str) -> list[float]:
    """Embed one query using the same Cloudflare model as stored chunks."""
    return embed_many([text])[0]


def search(query: str, k: int = 3, source_id: str | None = None):
    query_vec = embed(query)
    db = SessionLocal()
    try:
        query_rows = db.query(BookChunk)
        if source_id is not None:
            query_rows = query_rows.filter(BookChunk.source_id == source_id)
        results = query_rows.order_by(BookChunk.embedding.cosine_distance(query_vec)).limit(k).all()
        print(f"\n🔎 Query: {query}")
        for rank, chunk in enumerate(results, start=1):
            preview = (chunk.content or "")[:160].replace("\n", " ")
            print(f"\n[{rank}] chunk_id={chunk.chunk_id} | page={chunk.page_number} | source={chunk.source_title}")
            print(f"    {preview}...")
        return results
    finally:
        db.close()


if __name__ == "__main__":
    search("a sentence related to one of your chapter titles")
