"""Backend implementations for the agent's read tools and access policy."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from user_path import read_user_path as _read_user_path
from user_path import update_user_path as _update_user_path


_PROJECT_ROOT = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3])).resolve()
_AGENT_ROOT = _PROJECT_ROOT / "src" / "agent"
_GRAPH_PACKAGE = _AGENT_ROOT / "gen_graph"
if str(_GRAPH_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_GRAPH_PACKAGE))

DEFAULT_ALLOWED_TOOLS = frozenset({
    "read_graph", "read_db", "read_user_path", "read_roadmap_file", "read_log", "update_user_path",
})


def allowed_tools() -> set[str]:
    """Return the backend's configured agent capabilities.

    AGENT_ALLOWED_TOOLS is an optional comma-separated allowlist. An explicit
    empty value disables all tools; an unset value enables the built-in set.
    """
    configured = os.getenv("AGENT_ALLOWED_TOOLS")
    if configured is None:
        return set(DEFAULT_ALLOWED_TOOLS)
    return {name.strip() for name in configured.split(",") if name.strip() in DEFAULT_ALLOWED_TOOLS}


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
            "RETURN g.version AS version, g.course AS course, g.mode AS mode "
            "ORDER BY g.version DESC LIMIT 1",
            source_id=document_id,
        ).single()
        if graph is None:
            raise LookupError("No published knowledge graph is available for this document yet.")
        version = int(graph["version"])
        topics = [dict(record) for record in session.run(
            "MATCH (a:Atom {graph_version: $version}) "
            "RETURN a.node_id AS node_id, a.title AS title, "
            "a.learning_objective AS learning_objective, a.parent_topic AS topic, "
            "a.source_ref AS chunk_ids, a.toc_order AS toc_order, "
            "a.difficulty_weight AS difficulty_weight, "
            "a.estimated_time_min AS estimated_time_min, "
            "a.type AS type, a.misconceptions AS misconceptions "
            "ORDER BY coalesce(a.toc_order, 2147483647), a.title",
            version=version,
        )]
        edges = [dict(record) for record in session.run(
            "MATCH (a:Atom {graph_version: $version})-[r:PREREQUISITE_OF]->"
            "(b:Atom {graph_version: $version}) "
            "RETURN a.title AS prerequisite, b.title AS topic, "
            "a.node_id AS prerequisite_id, b.node_id AS dependent_id, "
            "r.rationale AS rationale "
            "ORDER BY a.title, b.title",
            version=version,
        )]
        return {"document_id": document_id, "version": version, "course": graph["course"],
                "mode": graph["mode"] or "knowledge_graph", "topics": topics, "prerequisites": edges}


def load_outline(document_id: str, chat_id: str) -> dict[str, Any]:
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    with neo4j_store.open_session() as session:
        graph = session.run(
            '''MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'})
            RETURN g.version AS version, g.course AS course, g.mode AS mode
            ORDER BY g.version DESC LIMIT 1''',
            source_id=document_id,
        ).single()
        if graph is None:
            raise LookupError('No published knowledge graph is available for this document yet.')
        topics = [dict(record) for record in session.run(
            '''MATCH (a:Atom {graph_version: $version})
            RETURN a.node_id AS node_id, a.title AS title, a.parent_topic AS topic
            ORDER BY coalesce(a.toc_order, 2147483647), a.title''',
            version=int(graph['version']),
        )]

    chapters = []
    by_title = {}
    for topic in topics:
        title = (topic.get('topic') or '').strip() or 'Course'
        if title not in by_title:
            by_title[title] = {'title': title, 'atom_ids': []}
            chapters.append(by_title[title])
        by_title[title]['atom_ids'].append(topic['node_id'])
    state_path = _PROJECT_ROOT / '.agent_chats' / chat_id / 'documents' / document_id / 'course.json'
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding='utf-8'))
        onboarding = state.get('onboarding') or {}
        if onboarding.get('status') == 'complete':
            topic_ids = {topic['node_id'] for topic in topics}
            planned = [{'title': item.get('title') or f'Phase {index + 1}',
                        'atom_ids': [atom_id for atom_id in item.get('atom_ids', []) if atom_id in topic_ids]}
                       for index, item in enumerate((onboarding.get('plan') or {}).get('chapters', []))]
            if any(item['atom_ids'] for item in planned):
                chapters = [item for item in planned if item['atom_ids']]
    return {'document_id': document_id, 'course': graph['course'],
            'mode': graph['mode'] or 'knowledge_graph', 'topics': topics, 'chapters': chapters}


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


def _read_chat_file(chat_id: str, document_id: str, filename: str) -> dict[str, Any]:
    if not isinstance(chat_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", chat_id):
        raise PermissionError("This chat file is not available without a valid chat context.")
    path = _PROJECT_ROOT / ".agent_chats" / chat_id / "documents" / document_id / filename
    try:
        resolved = path.resolve()
        resolved.relative_to((_PROJECT_ROOT / ".agent_chats").resolve())
    except (OSError, ValueError):
        raise PermissionError("This chat file is not available.") from None
    if not resolved.is_file():
        return {"available": False, "document_id": document_id, "content": None}
    if resolved.stat().st_size > 256 * 1024:
        raise ValueError("The requested chat file is larger than the allowed limit.")
    try:
        content = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ValueError("The requested chat file could not be read.") from None
    return {"available": True, "document_id": document_id, "content": content}


def dispatch_tool(name: str, arguments: dict[str, Any], authorized_document_id: str, chat_id: str | None = None) -> Any:
    """Apply backend capability and document policy before reading any data."""
    if name not in allowed_tools():
        raise PermissionError("The backend has not enabled this tool for the agent.")
    authorize_document(authorized_document_id)
    requested_id = arguments.get("document_id")
    if requested_id is not None and requested_id != authorized_document_id:
        raise PermissionError("The agent can only access the document selected for this chat.")
    if name == "read_graph":
        return _load_graph(authorized_document_id)
    if name in ("read_user_path", "update_user_path", "read_log", "read_roadmap_file"):
        if not chat_id:
            raise PermissionError("This chat data is not available without a chat context.")
        if name == "read_log":
            return _read_chat_file(chat_id, authorized_document_id, "log.json")
        if name == "read_roadmap_file":
            return _read_chat_file(chat_id, authorized_document_id, "roadmap_file.json")
        graph = _load_graph(authorized_document_id)
        topics = graph["topics"]
        if name == "read_user_path":
            return _read_user_path(chat_id, authorized_document_id, topics, graph.get("course"))
        return _update_user_path(
            chat_id, authorized_document_id, topics,
            arguments.get("event", ""), arguments.get("topic_updates", []), graph.get("course"),
        )
    if name == "read_db":
        chunk_ids = arguments.get("chunk_ids")
        query = arguments.get("query")
        if chunk_ids is not None:
            if query is not None:
                raise ValueError("Provide either query or chunk_ids, not both.")
            return _fetch_chunks(authorized_document_id, chunk_ids)
        if isinstance(query, str):
            return _search_chunks(authorized_document_id, query, arguments.get("limit", 5))
        raise ValueError("Provide a query or one or more chunk IDs.")
    raise ValueError("Unknown agent tool.")
