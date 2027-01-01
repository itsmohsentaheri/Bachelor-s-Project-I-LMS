# Frontend

The frontend is a static browser application served by `src/backend/server`. It uses plain HTML, CSS, and ordered classic JavaScript scripts; it has no frontend bundler or framework.

## Files

- `index.html` defines the workspace panels and loads the scripts in dependency order.
- `styles.css` loads the files under `styles/` in cascade order. They separate design tokens, the shell, individual views, and responsive rules.
- `scripts/core/` owns interface language, theme, and shared browser state.
- `scripts/shell/` owns navigation, settings, workspace events, and the `window.lmsShell` API.
- `scripts/chat/` manages conversations and the selected chat.
- `scripts/library/` handles file actions, uploads, and processing progress.
- `scripts/learning/` handles course requests, lessons, navigation, quizzes, and resource discovery.
- `scripts/graph/` contains graph layout and the viewer shared by the Library and Learning.

The browser loads classic scripts in dependency order from `index.html`. The shell initializes after the feature scripts.

## Application shell and views

The page is a single shell with a collapsible global sidebar, a routed main canvas, and a collapsible contextual right panel. Views are `<section class="app-view" data-view="…">` elements inside `#app-canvas`; `app-shell.js` switches them with `window.lmsShell.setView(view)` and persists the active view in `lms-active-view`.

| View | Purpose | Context panel |
| --- | --- | --- |
| `dashboard` | Home: continue learning, courses, progress, recent activity, quick actions | Hidden |
| `course` | Course workspace: lesson content, atom navigator, interactive teaching, assessments, and a graph popup for the current chat’s documents | Course outline, atoms, progress, sources |
| `chat` | AI assistant workspace with conversation history and markdown/math rendering | Selected document and context |
| `library` | Compact file list with search and filters, upload and processing panel, and a collapsible graph explorer | Hidden |

Sidebar state is stored in `lms-sidebar-collapsed`; the contextual panel state is stored in `lms-context-open`. On narrow screens the sidebar becomes an off-canvas drawer and the context panel becomes a drawer that opens on demand (its mobile open state is not persisted). Use `window.lmsShell.openCreate()` to find the Library upload panel and `window.lmsShell.openGraph()` to expand its graph explorer. The Library keeps downloads, process logs, and source deletion under each document's File actions.

The learning engine still renders into its original DOM hooks (`#course-view`, `#atom-strip`, `#agent-messages`, `#file-list`, `#graph-content`, `#roadmap-list`, `#upload-panel`, `#processing-progress`, and the quiz/lesson containers), so the existing event listeners, session persistence, and refresh-safe interactive submissions continue to work without a rewrite. The old panel toggles are retained as hooks but the shell now decides which view and contextual panel are visible.

## Interface language and theme

The workspace UI is bilingual (English/Persian) with RTL support. Static labels use `data-i18n` attributes; dynamic strings call `window.t(key, vars)` where the English source string is the dictionary key, `{name}` placeholders interpolate variables, and unknown keys fall back to the English source. Switching the interface language stores the choice, updates `document.documentElement.dir`, and re-renders translated views. New teaching and assessment requests use the interface language. Existing interactive sessions retain their original language and direction. The theme toggle switches the light/dark palettes through the `data-theme` attribute on `<html>` and respects `prefers-color-scheme` on first visit. A small inline script in `<head>` applies both before first paint.

The related-resource dialog can attach a public catalog result to a selected atom. Attached resources appear as purple nodes in the knowledge graph for that chat and graph version; their links are not added to lesson sources or assessments.

Start a chat message with `$ ` to include saved lessons, assessment activity, and learning history for the active chat and document. Use `$3` anywhere in a message to refer to the third atom in the displayed course list. The context is bounded; the assistant is told when records are omitted and should identify missing evidence.

Use **Ask for help** at the end of a lesson to open the study assistant alongside the course. Questions sent from that panel automatically include the chosen atom reference and its saved learning context. Closing the panel preserves the conversation and draft.

## Browser state and server boundary

Chat settings, selected document references, drafts, and cached workspace metadata live in localStorage under `lms-workspace`. Conversation messages and learning activity are also stored on the server, scoped to each chat and document. Question History displays recorded questions, submitted answers, and correct or expected answers when available. Clearing the conversation removes displayed messages but retains the learning activity and course progress. Source files and generated downloads can be restored from server storage or the local IndexedDB file store. The library can delete an original PDF while retaining the course and generated resources. The browser does not connect directly to PostgreSQL or Neo4j.

The UI calls the backend for PDF processing, graph import, status and progress, tutor chat, graph/roadmap data, and quiz reports. See [`PROCESS.MD`](PROCESS.MD) for the interaction sequence and [`TOOLS.MD`](TOOLS.MD) for the chat/tool boundary.

## Local development

Start the Node server from `src/backend/server` with `npm start`, then open `http://localhost:3000`. The server serves `index.html`, `styles.css`, and each script through an explicit static-file allowlist (`publicFiles` in `src/backend/server/http/assets.js`). Add new static assets to that allowlist before referencing them from the page.

There is no dedicated frontend test runner configured beyond `node --test`:

```bash
cd src/frontend && npm ci && npm test
```

The tests cover lesson and chat rendering, interactive progression, dialogs, and the i18n layer. Server integration tests also verify the static asset routes and the Question History button-to-API flow.
# Knowledge graph workspace

The course outline and its Knowledge graph button open a graph workspace backed by the `graph_view` roadmap action. The response contains persisted Neo4j `Topic` and `Atom` entities, `IN_TOPIC` memberships, and directed `PREREQUISITE_OF` and `CANDIDATE_PREREQUISITE_OF` relationships. Candidate links remain visually distinct; the active marker follows the existing planner's selected atom set. Atom IDs match the teaching runtime. Completion, availability, assessment scores, and optional assessment-based mastery come from the existing learner records; prerequisite links are informative and do not independently unlock lessons.

The frontend renders SVG using ELK Layered in a web worker. Topic structure groups atoms by persisted membership; dependency layout removes grouping constraints and displays atom dependencies; focused atom layout shows the selected atom's complete prerequisite chain and direct dependents. Topic structure can route a cross-topic dependency against the general layout direction when grouping conflicts with dependency ranks; arrowheads retain the actual direction. Layout is cached by graph structure, mode, and interface direction. The readable default is scrollable; Fit provides a smaller overview. The workspace initially renders at most 80 nodes and can progressively show more. Filtering can hide an edge when one of its endpoints is hidden. Topic nodes correspond to Neo4j topics, which represent source chapters; personalized planner chapters and teaching units are not graph nodes.
