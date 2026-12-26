"""Provider-configurable embeddings and CSV chunk-store retrieval."""
from __future__ import annotations

import math
import os
import threading
import warnings
from pathlib import Path

import requests
from dotenv import load_dotenv

from knowledge_graph.sources import chunk_store
from knowledge_graph.text import normalize_text


PROJECT_ROOT = Path(__file__).resolve().parents[6]
load_dotenv(PROJECT_ROOT / ".env")

EMBEDDING_SOURCE = (os.getenv("EMBEDDING_SOURCE") or "cloudflare").strip().lower()
EMBEDDING_DIM = 1024
GAPGPT_EMBEDDING_MODEL = os.getenv("GAPGPT_EMBEDDING_MODEL", "text-embedding-3-small").strip()
LOCAL_EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL_NAME", "models/bge-large-en-v1.5").strip()
EMBEDDING_DEVICE = (os.getenv("EMBEDDING_DEVICE") or "").strip() or None
EMBEDDING_BATCH_SIZE = max(1, int(os.getenv("EMBEDDING_BATCH_SIZE", "32")))

_LOCAL_MODEL = None
_LOCAL_MODEL_LOCK = threading.Lock()


def _cloudflare_config() -> tuple[str, str]:
    account_id = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or os.getenv("AGENT_CLOUDFLARE_ACCOUNT_ID") or "").strip()
    token = (os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or "").strip()
    if not account_id or not token:
        raise RuntimeError(
            "Cloudflare embeddings need CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_AUTH_TOKEN "
            "(or CLOUDFLARE_API_TOKEN) in the project .env."
        )
    return account_id, token


def _normalize(vectors: list[list[float]], expected_count: int) -> list[list[float]]:
    if not isinstance(vectors, list) or len(vectors) != expected_count:
        raise RuntimeError("Embedding provider returned an unexpected response; expected one vector per text.")
    normalized: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIM:
            size = len(vector) if isinstance(vector, list) else "unknown"
            raise RuntimeError(
                f"Embedding provider returned {size} dimensions; the database requires {EMBEDDING_DIM}."
            )
        values = [float(value) for value in vector]
        magnitude = math.sqrt(sum(value * value for value in values))
        if not magnitude:
            raise RuntimeError("Embedding provider returned an empty embedding vector.")
        normalized.append([value / magnitude for value in values])
    return normalized


def _gapgpt_embed_many(texts: list[str]) -> list[list[float]]:
    from openai import OpenAI

    base_url = (os.getenv("AGENT_BASE_URL") or "https://api.gapgpt.app/v1").strip()
    api_key = (os.getenv("AGENT_API_KEY") or os.getenv("AGENT_API_TOKEN") or "").strip()
    model = GAPGPT_EMBEDDING_MODEL
    if not api_key:
        raise RuntimeError("Set AGENT_API_KEY in .env to use GapGPT embeddings.")
    if not model:
        raise RuntimeError("Set GAPGPT_EMBEDDING_MODEL in .env to use GapGPT embeddings.")
    dimensions = int(os.getenv("GAPGPT_EMBEDDING_DIMENSIONS", str(EMBEDDING_DIM)))
    if dimensions != EMBEDDING_DIM:
        raise RuntimeError(f"GAPGPT_EMBEDDING_DIMENSIONS must be {EMBEDDING_DIM} for the current database schema.")
    try:
        response = OpenAI(base_url=base_url, api_key=api_key).embeddings.create(
            model=model,
            input=texts,
            dimensions=dimensions,
        )
    except Exception as exc:
        raise RuntimeError(f"GapGPT embedding request failed: {str(exc)[:300]}") from exc
    ordered = sorted(response.data, key=lambda item: item.index)
    return _normalize([item.embedding for item in ordered], len(texts))


def _local_model():
    """Load the local sentence-transformers model once per process."""
    global _LOCAL_MODEL
    if _LOCAL_MODEL is not None:
        return _LOCAL_MODEL
    with _LOCAL_MODEL_LOCK:
        if _LOCAL_MODEL is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ModuleNotFoundError as exc:
                raise RuntimeError(
                    "Local embeddings need sentence-transformers. Install it with "
                    "`uv pip install sentence-transformers` or set EMBEDDING_SOURCE=cloudflare."
                ) from exc
            path = Path(LOCAL_EMBEDDING_MODEL).expanduser()
            if not path.is_absolute():
                path = PROJECT_ROOT / path
            if not path.exists():
                raise RuntimeError(
                    f"Local embedding model not found at {path}. "
                    "Set EMBEDDING_MODEL_NAME to the model directory."
                )
            _LOCAL_MODEL = SentenceTransformer(str(path), device=EMBEDDING_DEVICE)
    return _LOCAL_MODEL


def _local_embed_many(texts: list[str]) -> list[list[float]]:
    model = _local_model()
    vectors = model.encode(
        texts,
        batch_size=EMBEDDING_BATCH_SIZE,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return _normalize([[float(value) for value in vector] for vector in vectors], len(texts))


def embed_many(texts: list[str]) -> list[list[float]]:
    """Embed texts using the configured local, Cloudflare, or GapGPT model.

    The BGE model returns 1024-dimensional vectors. CLS pooling matches the
    BGE sentence-transformer configuration used by earlier local embeddings;
    vectors are normalized to preserve cosine-similarity retrieval behavior.
    """
    if not isinstance(texts, list) or not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("Provide a non-empty list of non-blank texts to embed.")
    texts = [normalize_text(text) for text in texts]
    configured_model = LOCAL_EMBEDDING_MODEL if EMBEDDING_SOURCE == "local" else os.getenv("CLOUDFLARE_EMBEDDING_MODEL", "@cf/baai/bge-large-en-v1.5")
    if EMBEDDING_SOURCE in {"local", "cloudflare"} and "bge-large-en" in configured_model.lower() and any(
        any("\u0600" <= character <= "\u06ff" for character in text) for text in texts
    ):
        warnings.warn("The configured English embedding model may retrieve Persian text poorly; configure a multilingual 1024-dimensional model and rebuild embeddings.", stacklevel=2)
    if EMBEDDING_SOURCE == "local":
        return _local_embed_many(texts)
    if EMBEDDING_SOURCE == "gapgpt":
        return _gapgpt_embed_many(texts)
    if EMBEDDING_SOURCE != "cloudflare":
        raise RuntimeError("EMBEDDING_SOURCE must be 'local', 'gapgpt', or 'cloudflare'.")
    account_id, token = _cloudflare_config()
    model = os.getenv("CLOUDFLARE_EMBEDDING_MODEL", "@cf/baai/bge-large-en-v1.5").strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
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
    try:
        return _normalize(vectors, len(texts))
    except RuntimeError as exc:
        raise RuntimeError(f"Cloudflare {exc}") from exc


def embed(text: str) -> list[float]:
    """Embed one query using the same Cloudflare model as stored chunks."""
    return embed_many([text])[0]


def search(query: str, k: int = 3, source_id: str | None = None):
    query_vec = embed(query)
    results = chunk_store.search_all(query_vec, k, source_id)
    print(f"\n🔎 Query: {query}")
    for rank, chunk in enumerate(results, start=1):
        preview = (chunk.get("content") or "")[:160].replace("\n", " ")
        print(f"\n[{rank}] chunk_id={chunk.get('chunk_id')} | page={chunk.get('page_number')} "
              f"| source={chunk.get('source_title')}")
        print(f"    {preview}...")
    return results


if __name__ == "__main__":
    search("a sentence related to one of your chapter titles")
