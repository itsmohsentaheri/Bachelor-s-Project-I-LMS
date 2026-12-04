"""Agent-callable read tools for uploaded documents, chunks, and learning graphs.

Tool arguments are untrusted model output. Every dispatch is checked against the
document authorized by the backend request before it reaches either database.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from db_query.user_path import read_user_path as _read_user_path
from db_query.user_path import update_user_path as _update_user_path


_AGENT_ROOT = Path(__file__).resolve().parents[1]
_GRAPH_PACKAGE = _AGENT_ROOT / "gen_graph"
if str(_GRAPH_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_GRAPH_PACKAGE))

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_user_path",
            "description": "Read this chat's learning record: graph coverage, topic scores, evidence, and learning log. The backend binds it to the current chat and authorized document.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_user_path",
            "description": "Record a learner's demonstrated understanding of graph topics. Score only evidence from the learner's own answers or work; do not increase scores for merely reading an explanation or asking a question. Include concise evidence for each score.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event": {"type": "string", "minLength": 1, "maxLength": 500},
                    "topic_updates": {
                        "type": "array", "maxItems": 50,
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_id": {"type": "string", "minLength": 1, "maxLength": 200},
                                "score": {"type": "integer", "minimum": 0, "maximum": 100},
                                "evidence": {"type": "string", "maxLength": 500},
                            },
                            "required": ["node_id", "score", "evidence"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["event", "topic_updates"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "load_graph",
            "description": "Load the topics, learning objectives, and prerequisite links for the authorized uploaded document.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_chunks",
            "description": "Find the most relevant source passages in the authorized document for a topic or question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 1000},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_chunks",
            "description": "Load specific source passages by chunk ID, for example IDs returned by load_graph or search_chunks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chunk_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 8},
                },
                "required": ["chunk_ids"],
                "additionalProperties": False,
            },
        },
    },
]


def authorize_document(document_id: str) -> dict[str, Any]:
    """Verify that a document has stored chunks and a frozen graph."""
    if not isinstance(document_id, str) or not re.fullmatch(r"[a-f0-9]{64}", document_id):
        raise PermissionError("This document is not available to the agent.")

    from knowledge_graph.db.models import BookChunk
    from knowledge_graph.db.session import SessionLocal

    db = SessionLocal()
    try:
        row = (
            db.query(BookChunk.source_id, BookChunk.source_title)
            .filter(BookChunk.source_id == document_id)
            .first()
        )
        if row is None:
            raise PermissionError("This document is not available to the agent.")
        return {"document_id": document_id, "title": row.source_title or "Uploaded document"}
    finally:
        db.close()


def _load_graph(document_id: str) -> dict[str, Any]:
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    with neo4j_store.open_session() as session:
        graph = session.run(
            "MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'}) "
            "RETURN g.version AS version, g.course AS course ORDER BY g.version DESC LIMIT 1",
            source_id=document_id,
        ).single()
        if graph is None:
            raise LookupError("No published knowledge graph is available for this document yet.")
        version = int(graph["version"])
        topics = [dict(record) for record in session.run(
            "MATCH (a:Atom {graph_version: $version}) "
            "RETURN a.node_id AS node_id, a.title AS title, "
            "a.learning_objective AS learning_objective, a.parent_topic AS topic, "
            "a.source_ref AS chunk_ids ORDER BY coalesce(a.toc_order, 2147483647), a.title",
            version=version,
        )]
        edges = [dict(record) for record in session.run(
            "MATCH (a:Atom {graph_version: $version})-[r:PREREQUISITE_OF]->"
            "(b:Atom {graph_version: $version}) "
            "RETURN a.title AS prerequisite, b.title AS topic, r.rationale AS rationale "
            "ORDER BY a.title, b.title",
            version=version,
        )]
        return {"document_id": document_id, "version": version, "course": graph["course"], "topics": topics, "prerequisites": edges}


def _search_chunks(document_id: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    query = query.strip()
    if not query or len(query) > 1000:
        raise ValueError("The chunk search query must be 1 to 1000 characters.")
    limit = max(1, min(int(limit), 8))

    from knowledge_graph.db.models import BookChunk
    from knowledge_graph.db.session import SessionLocal
    from knowledge_graph.stages.stage_02_retrieval.vector_search import embed

    vector = embed(query)
    db = SessionLocal()
    try:
        rows = (
            db.query(BookChunk)
            .filter(BookChunk.source_id == document_id)
            .order_by(BookChunk.embedding.cosine_distance(vector))
            .limit(limit)
            .all()
        )
        return [{"chunk_id": row.chunk_id, "page": row.page_number, "text": row.content} for row in rows]
    finally:
        db.close()


def _fetch_chunks(document_id: str, chunk_ids: list[str]) -> list[dict[str, Any]]:
    if not isinstance(chunk_ids, list) or not chunk_ids or len(chunk_ids) > 8:
        raise ValueError("Request between 1 and 8 chunk IDs.")
    ids = list(dict.fromkeys(str(value)[:100] for value in chunk_ids))

    from knowledge_graph.db.models import BookChunk
    from knowledge_graph.db.session import SessionLocal

    db = SessionLocal()
    try:
        rows = (
            db.query(BookChunk)
            .filter(BookChunk.source_id == document_id, BookChunk.chunk_id.in_(ids))
            .all()
        )
        return [{"chunk_id": row.chunk_id, "page": row.page_number, "text": row.content} for row in rows]
    finally:
        db.close()


def dispatch_tool(name: str, arguments: dict[str, Any], authorized_document_id: str, chat_id: str | None = None) -> Any:
    """Authorize each tool call and force it to the request's document scope."""
    authorize_document(authorized_document_id)
    requested_id = arguments.get("document_id")
    if requested_id is not None and requested_id != authorized_document_id:
        raise PermissionError("The agent can only access the document selected for this chat.")
    if name == "load_graph":
        return _load_graph(authorized_document_id)
    if name in ("read_user_path", "update_user_path"):
        if not chat_id:
            raise PermissionError("This learning record is not available without a chat context.")
        graph = _load_graph(authorized_document_id)
        topics = graph["topics"]
        if name == "read_user_path":
            return _read_user_path(chat_id, authorized_document_id, topics, graph.get("course"))
        return _update_user_path(
            chat_id, authorized_document_id, topics,
            arguments.get("event", ""), arguments.get("topic_updates", []), graph.get("course"),
        )
    if name == "search_chunks":
        return _search_chunks(authorized_document_id, arguments.get("query", ""), arguments.get("limit", 5))
    if name == "fetch_chunks":
        return _fetch_chunks(authorized_document_id, arguments.get("chunk_ids", []))
    raise ValueError("Unknown agent tool.")
