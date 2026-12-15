# Frontend

The frontend is a static browser application served by `src/backend/server`. It uses plain HTML, CSS, and ordered classic JavaScript scripts; it has no frontend bundler or framework.

## Files

- `index.html` defines the workspace panels and loads the scripts in dependency order.
- `styles.css` contains layout, responsive rules, and component styling.
- `scripts/workspace-state.js` initializes DOM references and browser state, persists chat metadata in localStorage, and keeps binary files in IndexedDB.
- `scripts/chat-and-uploads.js` renders chats and files and handles upload state and processing progress.
- `scripts/course-data.js` loads graph and roadmap data and sends course actions.
- `scripts/course-rendering.js` renders lessons, units, chapters, and course navigation.
- `scripts/assessments.js` renders and submits opening, atom, chapter, and final assessments.
- `scripts/app-events.js` wires workspace controls, graph import/view behavior, and startup actions.

The scripts are regular browser scripts rather than ES modules. They execute in the listed order and share top-level declarations, so keep `index.html` ordering intact when changing or adding a script. DOM event handlers are registered by the later scripts after shared state and functions have been declared.

## Browser state and server boundary

Chat settings, selected document references, message history, and saved result metadata live in localStorage under `lms-workspace`. Source files and generated downloads are stored in IndexedDB when available; older saved files can be restored from the local file store. The browser does not connect directly to PostgreSQL or Neo4j.

The UI calls the backend for PDF processing, graph import, status and progress, tutor chat, graph/roadmap data, and quiz reports. See [`PROCESS.MD`](PROCESS.MD) for the interaction sequence and [`TOOLS.MD`](TOOLS.MD) for the chat/tool boundary.

## Local development

Start the Node server from `src/backend/server` with `npm start`, then open `http://localhost:3000`. The server serves `index.html`, `styles.css`, and each script through an explicit static-file allowlist in `routes.js`. Add new static assets to that allowlist before referencing them from the page.

There is no dedicated frontend test runner configured. For a quick check, confirm every script path in the HTML is served and run `node --check` on each JavaScript file. API and user-flow checks require the backend and its configured services.
