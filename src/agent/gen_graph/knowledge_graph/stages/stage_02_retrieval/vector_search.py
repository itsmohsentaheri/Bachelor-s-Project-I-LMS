import os
from pathlib import Path

from dotenv import load_dotenv

from knowledge_graph.db.session import SessionLocal
from knowledge_graph.db.models import BookChunk

_PROJECT_ROOT = Path(__file__).resolve().parents[6]
load_dotenv(_PROJECT_ROOT / ".env")

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-large-en-v1.5"  # 1024 dimensions, shared by chunking and retrieval


def _resolve_model_name() -> str:
    """Use EMBEDDING_MODEL_NAME when set, resolving relative paths locally.

    A directory value (for example ``models/bge-large-en-v1.5``) is loaded from
    disk; anything else is passed through as a Hugging Face repo id.
    """
    name = os.getenv("EMBEDDING_MODEL_NAME", "").strip()
    if not name:
        return DEFAULT_EMBEDDING_MODEL
    path = Path(name).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return str(path) if path.is_dir() else name


EMBEDDING_MODEL_NAME = _resolve_model_name()

_model = None  # lazy singleton: load once per process

def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    return _model

def embed(text: str) -> list[float]:
    """Embed and normalize queries with the same model used for stored PDF chunks."""
    vec = _get_model().encode([text], normalize_embeddings=True)[0]
    return [float(x) for x in vec]

def search(query: str, k: int = 3, source_id: str | None = None):
    query_vec = embed(query)
    db = SessionLocal()
    try:
        query_rows = db.query(BookChunk)
        if source_id is not None:
            query_rows = query_rows.filter(BookChunk.source_id == source_id)
        results = query_rows.order_by(BookChunk.embedding.cosine_distance(query_vec)).limit(k).all()
        print(f"\n🔎 Query: {query}")
        for rank, c in enumerate(results, start=1):
            preview = (c.content or "")[:160].replace("\n", " ")
            print(f"\n[{rank}] chunk_id={c.chunk_id} | page={c.page_number} | source={c.source_title}")
            print(f"    {preview}...")

        return results
    finally:
        db.close()

if __name__ == "__main__":
    search("a sentence related to one of your chapter titles")
