# Frontend

The frontend is a static browser application served by `src/backend/server`. It uses plain HTML, CSS, and ordered classic JavaScript scripts; it has no frontend bundler or framework.

## Files

- `index.html` defines the workspace panels and loads the scripts in dependency order.
- `styles.css` contains the design-system tokens (light/dark themes), layout, responsive rules, and component styling.
- `scripts/i18n.js` loads first and provides the bilingual interface: the `t()` translation helper, the English/Persian string dictionary, the UI language switcher (persisted in `lms-ui-language`), and the light/dark theme switcher (persisted in `lms-ui-theme`).
- `scripts/workspace-state.js` initializes DOM references and browser state, persists chat metadata in localStorage, and keeps binary files in IndexedDB.
- `scripts/chat-and-uploads.js` renders chats and files and handles upload state and processing progress.
- `scripts/course-data.js` loads graph and roadmap data and sends course actions.
- `scripts/course-rendering.js` renders lessons, units, chapters, and course navigation.
- `scripts/assessments.js` renders and submits opening, atom, chapter, and final assessments.
- `scripts/app-events.js` wires workspace controls, graph import/view behavior, and startup actions.

The scripts are regular browser scripts rather than ES modules. They execute in the listed order and share top-level declarations, so keep `index.html` ordering intact when changing or adding a script (`i18n.js` must stay first so `t()` exists for every later script). DOM event handlers are registered by the later scripts after shared state and functions have been declared.

## Interface language and theme

The workspace UI is bilingual (English/Persian) with full RTL mirroring. Static labels use `data-i18n` attributes; dynamic strings call `window.t(key, vars)` where the English source string is the dictionary key, `{name}` placeholders interpolate variables, and unknown keys fall back to the English source. Switching the language (topbar toggle) stores the choice, flips `document.documentElement.dir`, re-translates static labels, and dispatches a `uilanguagechange` event that `app-events.js` and `workspace-state.js` use to re-render dynamic views. Teaching-language behavior (per-lesson `fa`/`en`) is unchanged and still drives lesson content and the per-lesson document direction. The theme toggle switches the light/dark palettes through the `data-theme` attribute on `<html>` and respects `prefers-color-scheme` on first visit. A small inline script in `<head>` applies both before first paint.

## Browser state and server boundary

Chat settings, selected document references, message history, and saved result metadata live in localStorage under `lms-workspace`. Source files and generated downloads are stored in IndexedDB when available; older saved files can be restored from the local file store. The browser does not connect directly to PostgreSQL or Neo4j.

The UI calls the backend for PDF processing, graph import, status and progress, tutor chat, graph/roadmap data, and quiz reports. See [`PROCESS.MD`](PROCESS.MD) for the interaction sequence and [`TOOLS.MD`](TOOLS.MD) for the chat/tool boundary.

## Local development

Start the Node server from `src/backend/server` with `npm start`, then open `http://localhost:3000`. The server serves `index.html`, `styles.css`, and each script through an explicit static-file allowlist in `routes.js`. Add new static assets to that allowlist before referencing them from the page.

There is no dedicated frontend test runner configured beyond `node --test`:

```bash
cd src/frontend && npm ci && npm test
```

The tests cover bidi-aware lesson rendering and the i18n layer (translation, direction flip, and a check that every `t()` key exists in the Persian dictionary). Also run `node --check` on each JavaScript file after edits. API and user-flow checks require the backend and its configured services.
