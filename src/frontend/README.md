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
- `scripts/app-shell.js` owns the application shell: global sidebar, routed views, contextual right panel, dashboard, library filters, chat search, settings dialog, and the `window.lmsShell` API used by the other scripts. It loads last so it can call the learning-engine functions declared earlier.

The scripts are regular browser scripts rather than ES modules. They execute in the listed order and share top-level declarations, so keep `index.html` ordering intact when changing or adding a script (`i18n.js` must stay first so `t()` exists for every later script). DOM event handlers are registered by the later scripts after shared state and functions have been declared.

## Application shell and views

The page is a single shell with a collapsible global sidebar, a routed main canvas, and a collapsible contextual right panel. Views are `<section class="app-view" data-view="…">` elements inside `#app-canvas`; `app-shell.js` switches them with `window.lmsShell.setView(view)` and persists the active view in `lms-active-view`.

| View | Purpose | Context panel |
| --- | --- | --- |
| `dashboard` | Home: continue learning, courses, progress, recent activity, quick actions | Hidden |
| `course` | Course workspace: lesson content, atom navigator, interactive teaching, assessments | Course outline, atoms, progress, sources |
| `chat` | AI assistant workspace with conversation history and markdown/math rendering | Selected document and context |
| `create` | Course creation and upload flow, graph import, processing progress, result card | Hidden |
| `library` | Uploaded PDFs, processed courses, generated resources, search and filters | Hidden |
| `graph` | Dedicated knowledge-graph explorer with topic selection and roadmap integration | Selected document |

Sidebar state is stored in `lms-sidebar-collapsed`; the contextual panel state is stored in `lms-context-open`. On narrow screens the sidebar becomes an off-canvas drawer and the context panel becomes a drawer that opens on demand (its mobile open state is not persisted). The `window.lmsShell` API exposes `setView`, `getView`, `openDashboard`, `openMyLearning`, `openCourseForDocument`, `openChat`, `openCreate`, `openLibrary`, `openGraph`, `toggleSidebar`, `toggleContext`, `closeContext`, `onActiveChatChanged`, `refreshCourseChrome`, `onCourseCreated`, `hideCreationResult`, `applyChatSearch`, `applyLibraryFilter`, `afterAtomNavigate`, `refreshDynamicUI`, and `openSettings`.

The learning engine still renders into its original DOM hooks (`#course-view`, `#atom-strip`, `#agent-messages`, `#file-list`, `#graph-content`, `#roadmap-list`, `#upload-panel`, `#processing-progress`, and the quiz/lesson containers), so the existing event listeners, session persistence, and refresh-safe interactive submissions continue to work without a rewrite. The old panel toggles are retained as hooks but the shell now decides which view and contextual panel are visible.

## Interface language and theme

The workspace UI is bilingual (English/Persian) with RTL support. Static labels use `data-i18n` attributes; dynamic strings call `window.t(key, vars)` where the English source string is the dictionary key, `{name}` placeholders interpolate variables, and unknown keys fall back to the English source. Switching the interface language stores the choice, updates `document.documentElement.dir`, and re-renders translated views. The teaching language is selected independently for interactive lessons; lesson content keeps its own language and direction. The theme toggle switches the light/dark palettes through the `data-theme` attribute on `<html>` and respects `prefers-color-scheme` on first visit. A small inline script in `<head>` applies both before first paint.

## Browser state and server boundary

Chat settings, selected document references, message history, and saved result metadata live in localStorage under `lms-workspace`. Source files and generated downloads can be restored from server storage or the local IndexedDB file store. The chat workspace can clear conversation messages, and the library can delete an original PDF while retaining the course and generated resources. The browser does not connect directly to PostgreSQL or Neo4j.

The UI calls the backend for PDF processing, graph import, status and progress, tutor chat, graph/roadmap data, and quiz reports. See [`PROCESS.MD`](PROCESS.MD) for the interaction sequence and [`TOOLS.MD`](TOOLS.MD) for the chat/tool boundary.

## Local development

Start the Node server from `src/backend/server` with `npm start`, then open `http://localhost:3000`. The server serves `index.html`, `styles.css`, and each script through an explicit static-file allowlist (`publicFiles` in `src/backend/server/index.js`). Add new static assets to that allowlist before referencing them from the page.

There is no dedicated frontend test runner configured beyond `node --test`:

```bash
cd src/frontend && npm ci && npm test
```

The tests cover bidi-aware lesson rendering and the i18n layer (translation, direction flip, and a check that every `t()` key exists in the Persian dictionary). Also run `node --check` on each JavaScript file after edits. API and user-flow checks require the backend and its configured services.
# Knowledge graph workspace

The course outline and its Knowledge graph button open a graph workspace backed by the `graph_view` roadmap action. The response contains persisted Neo4j `Topic` and `Atom` entities, `IN_TOPIC` memberships, and directed `PREREQUISITE_OF` and `CANDIDATE_PREREQUISITE_OF` relationships. Candidate links remain visually distinct; the active marker follows the existing planner's selected atom set. Atom IDs match the teaching runtime. Completion, availability, assessment scores, and optional assessment-based mastery come from the existing learner records; prerequisite links are informative and do not independently unlock lessons.

The frontend renders SVG using ELK Layered in a web worker. Topic structure groups atoms by persisted membership; dependency layout removes grouping constraints and displays atom dependencies; focused atom layout shows the selected atom's complete prerequisite chain and direct dependents. Topic structure can route a cross-topic dependency against the general layout direction when grouping conflicts with dependency ranks; arrowheads retain the actual direction. Layout is cached by graph structure, mode, and interface direction. The readable default is scrollable; Fit provides a smaller overview. The workspace initially renders at most 80 nodes and can progressively show more. Filtering can hide an edge when one of its endpoints is hidden. Topic nodes correspond to Neo4j topics, which represent source chapters; personalized planner chapters and teaching units are not graph nodes.
