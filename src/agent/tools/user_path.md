# Per-chat user path

The backend stores one `user_path.json` file for each chat at:

```text
.agent_chats/<chat_id>/user_path.json
```

The directory is created when the chat makes its first agent request. The backend supplies the chat ID and selected document ID; neither value is accepted from a model tool call. The file keeps separate graph progress under `documents`, so changing the selected document in a chat does not overwrite earlier graph progress. The backend rechecks the selected document before reading or writing its profile.

## What the file tracks

- The top level has `schema_version`, `chat_id`, UTC `created_at` and `updated_at`, `active_document_id`, and a `documents` map keyed by document ID.
- Each document profile has its `document_id`, course title, timestamps, `topics`, `summary`, and `learning_log`.
- `topics` contains each topic in that document's published graph, with its `node_id`, title, score, status, evidence, and last assessment time. New graph topics are added with a null score and `unassessed` status.
- `summary` reports graph topic count, assessed topic count, mastered topic count, percent of graph topics mastered, and average score across assessed topics. A score of 80 or higher counts as mastered.
- `learning_log` stores concise assessment events, affected topic IDs, and timestamps. It is capped at the most recent 250 entries per document.

Scores should reflect evidence from the learner's own answers or work. Reading an explanation or asking a question does not demonstrate mastery. The agent records a short evidence note alongside each score, and keeps at most ten notes per topic.

## Agent functions

`read_user_path` returns the current chat's record, initializing it from the authorized graph when needed. `update_user_path` records an assessment event and topic scores. The backend obtains the chat and document scope from the active request, confirms topic IDs exist in that document's graph, validates score and text limits, and writes the JSON atomically. The model cannot choose an arbitrary filesystem path or another chat/document ID. Roadmap and log reads are scoped to `.agent_chats/<chat_id>/documents/<document_id>/roadmap_file.json` and `log.json`; if either has not been created, the read returns `available: false`.

The chat transcript remains in the workspace's existing browser storage. `user_path.json` is the server-side progress record, not a transcript archive. This app currently checks document availability and scope; it does not have per-person login or account ownership, so `chat_id` identifies a chat rather than an authenticated person.
