# Agent tools

This file documents the tools the tutor agent can request. The tool schemas live in this directory. The backend owns their implementations, checks permissions, and supplies the current chat and document context. The model cannot choose a database connection, filesystem path, chat ID, or document ID for a tool call.

## Available tools

### `read_chat_history`

Searches or pages through the centrally stored conversation for the current chat and document. Optional `query`, `offset`, and `limit` select messages in newest-first order; `next_offset` identifies the next page. The backend scopes this tool to the active conversation.

### `read_teaching_history`

Searches or pages through recorded onboarding and interactive lesson exchanges for the current chat and document, using the same optional `query`, `offset`, and `limit` fields.

### `read_graph`

Reads the published graph for the document selected in the current chat. The result contains the graph version and course, topic records (including learning objectives and source chunk IDs), the drawn `prerequisites`, and `candidate_prerequisites`. Knowledge-graph uploads publish the linear graph first, so `prerequisites` is empty until onboarding selects the goal-relevant induced subgraph from `candidate_prerequisites`. It takes no arguments. A published, frozen graph must exist for the selected document.

```json
{}
```

Use this to identify the course topics, topic IDs, objectives, and prerequisite relationships before explaining how a topic fits into the course.

### `read_db`

Reads passages from the selected document's PostgreSQL chunk records. Supply either a semantic `query` or explicit `chunk_ids`:

```json
{"query": "How does TCP congestion control work?", "limit": 4}
```

```json
{"chunk_ids": ["chunk-id-1", "chunk-id-2"]}
```

`query` must contain 1–1000 characters. `limit` is optional and ranges from 1 to 8 (default 5). `chunk_ids` accepts 1–8 IDs, each up to 100 characters. Do not supply both `query` and `chunk_ids`. Results include each passage's `chunk_id`, page number, and text. Search results use the document's vector embeddings; ID reads return only IDs belonging to the selected document. Cite the returned page numbers in answers grounded in these passages.

### `read_user_path`

Reads the current chat's progress for the selected document. It takes no arguments. On first use, the backend initializes the progress record from the published graph. The response includes topic scores and evidence, a progress summary, and the learning log. See [`user_path.md`](user_path.md) for the record fields and scoring guidance.

```json
{}
```

### `read_roadmap_file`

Reads the roadmap JSON file for the current chat and selected document. It takes no arguments. The backend reads only:

```text
.agent_chats/<chat_id>/documents/<document_id>/roadmap_file.json
```

The file is not created by this tool. If it does not exist, the result is `{"available": false, "document_id": "...", "content": null}`. If present, its parsed JSON is returned as `content`.

### `read_log`

Reads the log JSON file for the current chat and selected document. It takes no arguments. The backend reads only:

```text
.agent_chats/<chat_id>/documents/<document_id>/log.json
```

The file is not created by this tool. If it does not exist, the result is `{"available": false, "document_id": "...", "content": null}`. If present, its parsed JSON is returned as `content`.

### `update_user_path`

This existing write tool is also available by default. Use it only when the learner shows understanding through their own answer or work. Do not award mastery for asking a question or reading an explanation. Provide a concise event and zero or more topic updates:

```json
{
  "event": "Explained the purpose of the TCP three-way handshake",
  "topic_updates": [
    {
      "node_id": "topic-node-id",
      "score": 80,
      "evidence": "Correctly described SYN, SYN-ACK, and ACK and their roles."
    }
  ]
}
```

The event is limited to 500 characters. There can be up to 50 updates; each `node_id` must belong to the selected document's graph, scores must be integers from 0 to 100, and evidence is limited to 500 characters. The backend validates these values and writes the progress record atomically.

### `start_unit_test`

Requests the normal assessment for the currently selected unit when the learner explicitly asks to take it now. The application applies the same course eligibility checks and assessment flow as the unit test button.

### `set_learning_scope`

Sets a personal cutoff for the current chat and document. When a learner limits the course (for example, to the first half of a textbook), first call `read_graph`, choose the last included atom in graph order, then provide its ID and the learner's stated reason:

```json
{"include_through_node_id": "topic-node-id", "reason": "The learner wants to study only the first half."}
```

Atoms after that boundary are left out of the roadmap and atom navigator. The full graph retains them and marks them as outside the learner's requested scope. This setting is stored in the chat's course state.

## How dispatch works

1. The frontend sends the chat ID, selected document ID, and conversation to the backend. These values establish request scope; the model does not provide them as tool arguments.
2. The backend loads `AGENT_ALLOWED_TOOLS` and exposes only the enabled tool definitions to the model. Set it to a comma-separated allowlist, for example:

   ```env
   AGENT_ALLOWED_TOOLS=read_graph,read_db,read_user_path
   ```

   If unset, all tools documented above are enabled. An explicitly empty value disables all tools. Unknown names are ignored.
3. When the model requests a tool, the backend checks the allowlist again, validates that the selected document has stored chunks, and dispatches the request using the request's chat and document scope. Database and per-chat file access are performed by backend modules, not by the model or frontend.
4. The backend returns the result (or a bounded error) to the model. The model uses that result to form its response. A tool that was not enabled is unavailable to the model and is rejected if requested anyway.

The graph viewer endpoint uses the same `read_graph` permission check. `read_graph`, `read_db`, `read_user_path`, `read_roadmap_file`, and `read_log` are read tools; `update_user_path` and `set_learning_scope` write chat-scoped learning state.
