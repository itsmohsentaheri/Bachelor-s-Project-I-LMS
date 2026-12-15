# Frontend: tutor and tool requests

The browser presents the tutor chat and sends user messages to `POST /api/agent/chat`. It does not call model tools itself and must not be treated as an authorization boundary. The backend supplies the model with enabled tool schemas, binds each call to the active chat and document, validates arguments, and executes database or file access.

The graph panel uses `POST /api/agent/graph`, while roadmap and course actions use `POST /api/agent/roadmap`; quiz actions use `POST /api/agent/quiz`. Requests include the selected `document_id` and, where required, `chat_id`. The backend rejects missing or malformed scope values.

Tool names, JSON contracts, permissions, and execution behavior are documented in [`src/agent/TOOLS.MD`](../agent/TOOLS.MD) and the more detailed [`src/agent/tools/TOOLS.md`](../agent/tools/TOOLS.md). Browser-visible chat output is not a substitute for those server-side checks.
