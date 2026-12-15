# Backend: tool execution and access control

The backend is the security boundary for tutor tools. `agent_chat.py` loads tool definitions from `src/agent/tools`; `agent_tools.py` decides which tools are exposed, authorizes tool calls again at dispatch, validates arguments, and binds access to the active request's `chat_id` and `document_id`.

Set `AGENT_ALLOWED_TOOLS` to a comma-separated allowlist. If unset, the documented tool set is enabled; an empty value disables all tools. Unknown names are ignored. Database queries, graph reads, file reads, and progress writes use backend-owned modules; the model cannot supply a database connection or arbitrary filesystem path.

The main tool implementations are:

- `read_graph`: loads the published graph for the authorized document.
- `read_db`: retrieves source passages from the document-scoped chunk store.
- `read_user_path` and `update_user_path`: read or update progress for the active chat and document.
- `read_roadmap_file` and `read_log`: read only named files under the active chat/document directory.
- `set_learning_scope`: records a learner-selected atom boundary in course state.

The canonical tool schemas, arguments, and model-use guidance are maintained in [`src/agent/tools/TOOLS.md`](../../agent/tools/TOOLS.md). This document describes the backend enforcement layer; do not duplicate or independently redefine the JSON schemas here.
