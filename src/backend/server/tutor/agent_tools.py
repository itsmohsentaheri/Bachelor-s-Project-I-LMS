"""Backend implementations for the agent's read tools and access policy."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from persistence.user_path import read_user_path as _read_user_path
from persistence.user_path import update_user_path as _update_user_path


_PROJECT_ROOT = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4])).resolve()
_AGENT_ROOT = _PROJECT_ROOT / "src" / "agent"
_GRAPH_PACKAGE = _AGENT_ROOT / "gen_graph"
if str(_GRAPH_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_GRAPH_PACKAGE))

DEFAULT_ALLOWED_TOOLS = frozenset({
    "read_graph", "read_db", "read_chat_history", "read_teaching_history", "read_user_path", "read_roadmap_file", "read_log", "update_user_path",
    "set_learning_scope", "start_unit_test",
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


def authorize_document(document_id: str, allow_graph_only: bool = False) -> dict[str, Any]:
    """Verify that a document has stored chunks or a published graph."""
    if not isinstance(document_id, str) or not re.fullmatch(r"[a-f0-9]{64}", document_id):
        raise PermissionError("This document is not available to the agent.")

    from knowledge_graph.sources import chunk_store

    title = chunk_store.document_title(document_id)
    if title is None and not chunk_store.has_document(document_id):
        if allow_graph_only:
            return {"document_id": document_id, "title": "Imported graph"}
        from knowledge_graph.stages.stage_08_review_publish import neo4j_store

        with neo4j_store.open_session() as session:
            graph = session.run(
                "MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'}) "
                "RETURN g.course AS course ORDER BY g.version DESC LIMIT 1",
                source_id=document_id,
            ).single()
        if graph is None:
            raise PermissionError("This document is not available to the agent.")
        title = graph["course"]
    return {"document_id": document_id, "title": title or "Uploaded document"}


def _load_graph(document_id: str) -> dict[str, Any]:
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    def _json_field(value: Any, default: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value) if value.strip() else default
            except ValueError:
                return default
        return value if isinstance(value, type(default)) else default

    with neo4j_store.open_session() as session:
        graph = session.run(
            "MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'}) "
            "WITH g ORDER BY g.version DESC LIMIT 1 "
            "CALL (g) { "
            "  OPTIONAL MATCH (a:Atom {graph_version: g.version}) "
            "  WITH a ORDER BY coalesce(a.toc_order, 2147483647), a.title "
            "  RETURN collect(CASE WHEN a IS NULL THEN null ELSE { "
            "    node_id: a.node_id, title: a.title, learning_objective: a.learning_objective, "
            "    topic: a.parent_topic, chunk_ids: a.source_ref, toc_order: a.toc_order, "
            "    source_passages: a.source_passages, related_resources: a.related_resources, source_coverage: a.source_coverage, "
            "    source_relevance: a.source_relevance, rejected_source_chunk_ids: a.rejected_source_chunk_ids, "
            "    difficulty_weight: a.difficulty_weight, estimated_time_min: a.estimated_time_min, "
            "    type: a.type, misconceptions: a.misconceptions } END) AS topics "
            "} "
            "CALL (g) { "
            "  OPTIONAL MATCH (a:Atom {graph_version: g.version})-[r:PREREQUISITE_OF]->(b:Atom {graph_version: g.version}) "
            "  WITH a, r, b ORDER BY a.title, b.title "
            "  RETURN collect(CASE WHEN a IS NULL THEN null ELSE { "
            "    prerequisite: a.title, topic: b.title, prerequisite_id: a.node_id, "
            "    dependent_id: b.node_id, rationale: r.rationale } END) AS prerequisites "
            "} "
            "CALL (g) { "
            "  OPTIONAL MATCH (a:Atom {graph_version: g.version})-[r:CANDIDATE_PREREQUISITE_OF]->(b:Atom {graph_version: g.version}) "
            "  WITH a, r, b ORDER BY a.title, b.title "
            "  RETURN collect(CASE WHEN a IS NULL THEN null ELSE { "
            "    prerequisite: a.title, topic: b.title, prerequisite_id: a.node_id, "
            "    dependent_id: b.node_id, rationale: r.rationale } END) AS candidates "
            "} "
            "RETURN g.version AS version, g.course AS course, g.mode AS mode, topics, prerequisites, candidates",
            source_id=document_id,
        ).single()
        if graph is None:
            raise LookupError("No published knowledge graph is available for this document yet.")
        topics = [dict(row) for row in graph["topics"] if row]
        for topic in topics:
            topic["source_passages"] = _json_field(topic.get("source_passages"), [])
            topic["related_resources"] = _json_field(topic.get("related_resources"), [])
            topic["source_relevance"] = _json_field(topic.get("source_relevance"), {})
            topic["rejected_source_chunk_ids"] = list(topic.get("rejected_source_chunk_ids") or [])
        goal_edges = [dict(row) for row in graph["prerequisites"] if row]
        candidate_edges = [dict(row) for row in (graph.get("candidates") or []) if row]
        # Knowledge-graph uploads publish the linear graph first (atoms only,
        # no drawn edges) and keep prerequisite candidates aside. The onboarding
        # planner selects the goal-relevant induced subgraph from those
        # candidates, so `prerequisites` stays the drawn graph and
        # `candidate_prerequisites` is the pool it selects from.
        return {"document_id": document_id, "version": int(graph["version"]),
                "course": graph["course"], "mode": graph["mode"] or "knowledge_graph",
                "topics": topics, "prerequisites": goal_edges,
                "candidate_prerequisites": candidate_edges}


def load_outline(document_id: str, chat_id: str) -> dict[str, Any]:
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    with neo4j_store.open_session() as session:
        graph = session.run(
            """
            MATCH (g:GraphVersion {source_id: $source_id, status: 'frozen'})
            WITH g ORDER BY g.version DESC LIMIT 1
            CALL (g) {
              OPTIONAL MATCH (a:Atom {graph_version: g.version})
              WITH a ORDER BY coalesce(a.toc_order, 2147483647), a.title
              RETURN collect(CASE WHEN a IS NULL THEN null ELSE {
                node_id: a.node_id, title: a.title, topic: a.parent_topic
              } END) AS topics
            }
            RETURN g.version AS version, g.course AS course, g.mode AS mode, topics
            """,
            source_id=document_id,
        ).single()
        if graph is None:
            raise LookupError('No published knowledge graph is available for this document yet.')
        topics = [dict(record) for record in graph['topics'] if record]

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

    from knowledge_graph.sources import chunk_store
    from knowledge_graph.stages.stage_02_retrieval.vector_search import embed

    vector = embed(query)
    return [{"chunk_id": row["chunk_id"], "page": row["page_number"], "text": row["content"], "provenance": row.get("provenance", "unknown")}
            for row in chunk_store.search(document_id, vector, limit)]


def _fetch_chunks(document_id: str, chunk_ids: list[str]) -> list[dict[str, Any]]:
    if not isinstance(chunk_ids, list) or not chunk_ids or len(chunk_ids) > 8:
        raise ValueError("Request between 1 and 8 chunk IDs.")
    ids = list(dict.fromkeys(str(value)[:100] for value in chunk_ids))

    from knowledge_graph.sources import chunk_store

    return [{"chunk_id": row["chunk_id"], "page": row["page_number"], "text": row["content"], "provenance": row.get("provenance", "unknown")}
            for row in chunk_store.fetch(document_id, ids)]


def _embedded_source_chunks(document_id: str) -> list[dict[str, Any]]:
    """Document passages embedded in the published graph's atoms."""
    try:
        graph = _load_graph(document_id)
    except Exception:
        return []
    chunks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for topic in graph.get("topics") or []:
        for passage in topic.get("source_passages") or []:
            if not isinstance(passage, dict):
                continue
            if passage.get("provenance") != "document" or not passage.get("page_number"):
                continue
            chunk_id = str(passage.get("chunk_id") or "")
            if chunk_id and chunk_id in seen:
                continue
            if chunk_id:
                seen.add(chunk_id)
            chunks.append({
                "chunk_id": chunk_id,
                "page": passage.get("page_number"),
                "text": passage.get("text") or "",
                "provenance": "document",
            })
    return chunks


def _search_embedded(document_id: str, query: str, limit: int) -> list[dict[str, Any]]:
    from knowledge_graph.sources.atom_sources import atom_query_terms, score_passage

    terms = atom_query_terms({"title": query})
    if not terms:
        return []
    idf = {term: 1.0 for term in terms}
    scored = []
    for chunk in _embedded_source_chunks(document_id):
        score = score_passage(terms, idf, chunk["text"])["score"]
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _, chunk in scored[: max(1, int(limit))]]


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


def dispatch_tool(name: str, arguments: dict[str, Any], authorized_document_id: str,
                  chat_id: str | None = None, allow_graph_only: bool = False) -> Any:
    """Apply backend capability and document policy before reading any data."""
    if name not in allowed_tools():
        raise PermissionError("The backend has not enabled this tool for the agent.")
    authorize_document(authorized_document_id,
                       allow_graph_only=allow_graph_only or name in ("read_graph", "set_learning_scope"))
    requested_id = arguments.get("document_id")
    if requested_id is not None and requested_id != authorized_document_id:
        raise PermissionError("The agent can only access the document selected for this chat.")
    if name == "read_graph":
        return _load_graph(authorized_document_id)
    if name in ("read_chat_history", "read_teaching_history"):
        if not chat_id:
            raise PermissionError("This chat data is not available without a chat context.")
        from persistence import learning_history
        search = learning_history.search_conversation if name == 'read_chat_history' else learning_history.search_teaching_conversation
        return search(chat_id, authorized_document_id, arguments.get('query', ''),
                      arguments.get('offset', 0), arguments.get('limit', 20))
    if name == "set_learning_scope":
        if not chat_id:
            raise PermissionError("A chat is required to save a personal learning scope.")
        from process.stages.stage_02_adaptive_teaching import course
        result = course.set_learning_scope(
            authorized_document_id, chat_id,
            arguments.get("include_through_node_id", ""),
            arguments.get("reason", ""),
        )
        return {"scope_update": result.get("scope_update"),
                "learning_scope": result.get("learning_scope")}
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
            chunks = _fetch_chunks(authorized_document_id, chunk_ids)
            if not chunks:
                embedded = {c["chunk_id"]: c for c in _embedded_source_chunks(authorized_document_id)}
                chunks = [embedded[str(cid)] for cid in chunk_ids if str(cid) in embedded]
            return [chunk for chunk in chunks if chunk.get("provenance") == "document" and chunk.get("page")]
        if isinstance(query, str):
            try:
                chunks = _search_chunks(authorized_document_id, query, arguments.get("limit", 5))
            except Exception:
                chunks = []
            if not chunks:
                chunks = _search_embedded(authorized_document_id, query, arguments.get("limit", 5))
            return [chunk for chunk in chunks if chunk.get("provenance") == "document" and chunk.get("page")]
        raise ValueError("Provide a query or one or more chunk IDs.")
    raise ValueError("Unknown agent tool.")
