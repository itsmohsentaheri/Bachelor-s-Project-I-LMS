# Agent: tool contracts

`tools/` defines the model-facing tool schemas and usage instructions. It does not implement database or filesystem access. Runtime implementations live in `src/backend/server/tutor/agent_tools.py`, and `agent_chat.py` supplies the selected chat/document context and enabled tool definitions to the model.

The tool set includes graph reads, evidence retrieval, per-chat learner progress reads/updates, roadmap/log file reads, and learner-selected scope changes. Tool calls must stay within the active document and chat. IDs and paths come from the authorized request context; the model must not choose a database connection or arbitrary file path.

Permission behavior is controlled by `AGENT_ALLOWED_TOOLS`: unset enables the documented set, an empty value disables all tools, and a comma-separated value enables only named tools. The backend checks permission both when advertising tools and when dispatching a call. Graph reads used by the UI are subject to the same authorization behavior.

The canonical schemas, argument constraints, and model-use rules are in [`tools/TOOLS.md`](tools/TOOLS.md). Per-chat progress fields and update semantics are in [`tools/user_path.md`](tools/user_path.md). Backend enforcement details are in [`src/backend/server/TOOLS.MD`](../backend/server/TOOLS.MD).
