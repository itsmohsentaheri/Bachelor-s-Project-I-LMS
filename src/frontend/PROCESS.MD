# Frontend: learner and upload flow

## PDF processing

1. The learner selects a PDF, document kind, output mode, and course name.
2. The browser validates the selection and sends the file body to `POST /api/process`, with upload metadata in headers/query parameters and an `X-Job-Id` for progress tracking.
3. The browser polls `GET /api/progress?id=...` and renders stage, percent, elapsed time, and recent activity.
4. On success, the CSV response and document ID are attached to the current chat; the frontend refreshes the graph and roadmap views.

The server enforces the authoritative 20 MB limit and validates document kind and output mode. See the backend process document for server and worker details.

## Course flow

After selecting a processed document, the browser loads the outline/roadmap and graph as needed. It then renders onboarding or a starting quiz depending on course mode, followed by lessons, atom tests, chapter quizzes, and the final quiz. Course actions are sent to `/api/agent/roadmap` or `/api/agent/quiz`; the browser displays the returned state and sends learner answers when submitted.

## Persistence

Local workspace metadata is serialized to localStorage. Binary file contents use IndexedDB; generated files can also be fetched from the backend. Changing chats restores each chat's selected document, course settings, draft, and open panel where saved.
