# Frontend: graph interface

This document covers only the browser side of knowledge-graph workflows. Graph generation, validation, and persistence are implemented by `src/agent/gen_graph/knowledge_graph/` and orchestrated by the backend.

## Browser responsibilities

- The graph panel displays topics and prerequisite links for the selected processed document.
- Graph import accepts CSV, JSON, JSON-LD, GraphML, and XML files as advertised by the file input. The browser sends the file to `POST /api/graph-upload` and renders the normalized response.
- A roadmap is loaded for the selected chat/document and supplies the atoms and chapters used by course navigation.
- The selected document ID scopes graph and roadmap requests; the browser does not submit Cypher or access the graph database directly.

## Relevant modules

- `scripts/course-data.js` requests and caches graph and roadmap data and renders their previews.
- `scripts/app-events.js` handles graph panel selection, graph upload, and graph navigation interactions.
- `scripts/workspace-state.js` holds graph and roadmap caches and restores selected workspace state.
- `index.html` contains `#graph-panel`, `#roadmap-panel`, and their content containers.

The backend API contract and graph import checks are documented in `src/backend/server/GENGRAPH.MD`; pipeline stages and Neo4j publication are documented in `src/agent/GENGRAPH.MD`.
