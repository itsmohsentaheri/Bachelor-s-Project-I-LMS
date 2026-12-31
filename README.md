# Bachelor's Project I — LMS

An LLM-powered learning-management project that turns a PDF textbook or lecture
notes into a structured course graph. Each learning atom embeds a self-contained
snapshot of the source passages that support it, so teaching and assessment do
not depend on the temporary chunk store at runtime. Each upload produces one of
two outputs:

- **Prerequisite knowledge graph** — topics and learning atoms connected by
  `PREREQUISITE_OF` edges and published to Neo4j for request-driven traversal.
- **Linear reading path** — the same topics and atoms walked in the book's
  table-of-contents order, exported as CSV/JSON for sequential reading.

Both outputs feed an agent-led tutor that teaches units of related atoms through
standard lessons and tests or interactive lessons.

## Knowledge graph explorer

The course workspace provides an interactive view of the persisted Neo4j graph,
using the same atom IDs as the teaching runtime. Topic structure groups atoms
by their stored topic membership; dependency layout emphasizes prerequisite
direction; and focused atom view shows a selected atom's prerequisite chain
and direct dependents. The explorer distinguishes actual and candidate
prerequisite links and shows available learner progress without changing course
progression or mastery. Atoms can be opened from their details when available.

Search, filters, relationship toggles, zoom, pan, and an overview fit control
support navigation in English (left-to-right) and Persian (right-to-left).
The readable default view may require scrolling. Topic grouping can make some
cross-topic links run against the overall layout direction; their arrowheads
still show the stored direction, and dependency layout removes the grouping
constraint. Cycles are reported when present. See
[`src/frontend/README.md`](src/frontend/README.md#knowledge-graph-workspace)
for implementation details.

Project documents, including the presentation and engineer onboarding guide,
are available in [docs/documents](docs/documents/).

## How a course runs

Every upload is chunked and embedded once (Stage 0) and stored in
`.chunk_store/<document_id>.csv`. The graph stages then work only on that
upload's chunks.

**Building the course**

- **Linear** uploads run Stages 0-5 and Stage 9, which walks the tree in
  document order and writes `reading_path.json` plus
  `<course>-reading-path.csv`. Atoms are published to Neo4j with
  `mode = "linear"` and no prerequisite edges.
- **Knowledge graph** uploads build the linear graph first: Stages 0-8 find
  prerequisites, cross-branch links, and validation, then publish the atoms
  (no drawn edges) to Neo4j and keep the prerequisite candidates aside as
  `CANDIDATE_PREREQUISITE_OF`. The onboarding interview learns the learner's
  goal and draws only the goal-relevant induced subgraph from those
  candidates.

**Teaching**

Both modes use the same chapter loop. Adaptive teaching (on by default) plans
**Teaching Units** — one or more related atoms — and writes one depth-aware
lesson per unit, with the following progression rules:

1. Plan the chapter: score atoms, group related ones, and choose brief,
   standard, or deep depth. Plans are saved and reused; roadmap reads never
   trigger planning.
2. Teach one unit using the atom's embedded source passages, with structured
   explanations and page citations. Passages are filtered for document
   provenance and valid pages; legacy atoms without embedded snapshots fall back
   to chunk-store retrieval. Imported graph metadata is not treated as textbook
   text.
3. For a standard lesson, pass the unit test with at least 70% to complete
   the unit and unlock the next one. Atom practice questions are also available.
4. Completing an interactive lesson completes its unit without a separate
   unit test. The completion message offers the next unit, or the chapter quiz
   when the chapter is complete. Passing the chapter quiz unlocks the next
   chapter.
5. Once all chapters meet their progression requirements, the final quiz
   becomes available.

Set `ADAPTIVE_TEACHING_ENABLED=0` to restore the original one-atom lesson path.

**Interactive lessons**

Choose English or Persian when starting an interactive lesson. The selected
language is saved with the session, which presents lesson sections and questions
progressively and can be resumed later. Answers, feedback, and lesson progress
are persisted in the course state. A cached, unverified lesson is retried when
starting a new interactive session; interactive teaching requires a validated
structured lesson. Failed drafts remain available for review and do not by
themselves mark atoms as taught.

The course workspace presents lessons, interactive questions, answers, feedback,
and assessments as messages alongside the assistant chat. The learner can ask
follow-up questions while studying and, in a standard lesson, ask the assistant
to start the current unit test. **Question History** opens a dialog with recorded
questions, submitted answers, and correct or expected answers when available.
**Full list** opens the course's atoms in a separate dialog.

During graph construction, the resource catalog is searched once per chapter;
the results are shared by the chapter's atoms. Available resources appear in
node details and lesson content as additional references.

If genuine source passages are unavailable, the system reports insufficient
source material rather than presenting imported graph titles or objectives as
book passages. Legacy chunks without verified provenance are not assumed to be
document evidence. See [`docs/process_flow.md`](docs/process_flow.md) for the
session and source-validation details.

If a unit reports that no verified instructional source is available, check
that its PDF was processed successfully and that its stored chunks contain
document provenance and page numbers. Retrieval failures can also prevent
passages from being found; check the server logs for chunk retrieval or search
errors. A saved insufficient-source draft may need to be reworked after the
source problem is resolved.

Lessons and assessment feedback render Markdown and mathematical notation,
including mixed Persian and English text. The browser uses locally bundled
Marked, KaTeX, and DOMPurify assets; no CDN is required for rendering.

**Knowledge-graph onboarding**

Knowledge-graph courses start with an adaptive interview instead of an opening
quiz. As soon as the linear graph is published, the web UI starts onboarding
automatically. Every question is grounded in the actual PDF: the agent receives
the course outline (chapters, topics, learning objectives) and source excerpts,
and names specific chapters or topics from the outline. It asks one question at
a time to learn the learner's exact goal — what they want to understand, do, or
solve — plus prior knowledge, available time, and focus topics, and stops as
soon as that goal and scope are clear.

The resulting profile drives plan-time pruning: `onboarding.build_plan` keeps
the atoms that serve those goals, records the rest in `plan.skipped` with a
reason, and re-inserts the prerequisites of every selected atom so no lesson
has a gap. If no goals were captured, the full course is used. Atoms outside
the plan cannot be taught. The learner then follows the same chapter loop as
linear mode.

The profile is accumulated across turns. If the interview reaches its turn cap,
or a reply carries no usable profile, the agent re-reads the whole conversation
to extract the learner's goal before planning (`onboarding.summarize`), so the
roadmap never silently falls back to the full course. Onboarding requests also
retry with a larger token budget when a reasoning model spends its whole budget
on hidden thinking and returns no answer.

The personalized plan is an induced subgraph of the prerequisite candidates:
the selected atoms plus their transitive prerequisites form the node set, and
`plan.edges` keeps only links whose two endpoints are both in that set. The
roadmap and graph view draw only those edges, so the learner is taught and
shown only the nodes relevant to their goals and the prerequisites those nodes
need.

**Assessment policy**

Questions are book-first. The assessment agent reuses the book's own questions
verbatim when it can find them (numbered questions, question sentences, or
exercise sections) and only generates a question from the book's own text when
the book has none. Each question is tagged `origin: "book" | "generated"` so
the UI can show where it came from.

The full state machine, API actions, and data shapes are documented in
[`docs/process_flow.md`](docs/process_flow.md) with a rendered diagram
(`docs/process_flow.svg` / `.png`).

## Conversation and browser state

The browser stores chat and document selections, drafts, display settings, and
cached workspace metadata in localStorage. Conversation messages and the learner
activity journal are stored centrally in `.local_data/learning_history.sqlite3`,
scoped to the chat and document. The journal supports lesson history, assistant
context, and Question History; protect and back up this file as learner data.
Clearing a conversation removes its displayed messages while retaining the
learning activity and course progress. Earlier interactions that were never
recorded cannot be reconstructed.

Uploaded files and generated downloads are retained in the configured server
storage, with IndexedDB as a fallback for older browser-saved files. Use
**Delete PDF** in the library to remove an uploaded original while keeping the
course and generated resources.

After the page finishes loading or a document finishes processing, a lightweight
outline request saves only topic and chapter names for that chat. The Graph and
Roadmap panels show these names immediately; full graph details and course
progress are fetched only when a topic or the full course is opened.
The Files panel uses saved filenames immediately and reads saved file contents
only when a PDF is processed or a CSV is downloaded.

## Layout

- `src/frontend/` contains the browser interface, with scripts grouped by feature and styles split by view.
- `src/backend/server/` contains the Node.js web server, its Python workers,
  and server setup instructions. HTTP, jobs, tutoring, and persistence are separate modules.
- `src/agent/gen_graph/knowledge_graph/` contains the Python graph pipeline
  package.
- `src/agent/process/` contains the tutor: onboarding, chapter teaching, atom
  tests, chapter quizzes, and book-first question building.
- `docs/` contains the process-flow documentation and diagrams.

The pipeline package contains ten numbered stage directories in `stages/`; each
has its code and a `README.md`, and each LLM prompt template is stored beside
its stage implementation. Shared storage code is in `db/`, source and evidence handling is in `sources/`, and model support is in `llm/`. Automated checks are in `tests/`.

Generated artifacts are not committed: graph checkpoints and LLM caches live in
`.graph_jobs/<fingerprint>/`, and per-chat learner progress lives in
`.agent_chats/<chat_id>/documents/<document_id>/course.json`.

## Output modes

- **Knowledge graph** (`--mode knowledge_graph`, default) downloads
  `<course>-graph.csv` (atoms in table-of-contents order; goal-based edges are
  selected after onboarding).
- **Linear reading path** (`--mode linear`) downloads
  `<course>-reading-path.csv` and also writes `reading_path.json`.

The web UI exposes this choice as an **Output** selector. Because both modes
share `graph_work/`, switching modes for the same PDF reuses the already
generated chunks, outline, tree, and atoms.

## Source snapshots and coverage

During graph generation each atom is matched to source chunks using its full
context (title, decomposition summary, learning objective, concept terms, and
formulas) with hybrid semantic + lexical retrieval. The complete text and
metadata of the selected chunks are copied into `atom["source_passages"]` —
chunk ID, document ID, real PDF page number, provenance, source type, content
hash, extraction metadata, and order. Runtime teaching, quiz, onboarding, and
citation code read these embedded passages as the authoritative snapshot.

Each atom carries a `source_coverage` status:

- `verified` — deterministic provenance and relevance checks confirm sufficient
  coverage of the learning objective.
- `semantically_verified` — deterministic relevance was `unverified`, but a
  semantic verifier confirmed every required objective component against valid
  retrieved passages with verbatim quotes; deterministic gates are never bypassed.
- `unverified` — relevant passages were accepted but evidence sufficiency could
  not be established.
- `insufficient` — coverage could not be established; the atom is retained and
  flagged for review.

`deterministic_status`, `semantic_status`, and `semantic_upgrade` are preserved
separately in `atom["source_relevance"]`. Extraction quality (`ok`, `degraded`,
`failed`, `unknown`) is recorded per page at PDF extraction time and propagated
into each snapshot; it is kept separate from source relevance.

## Storage

- The CSV chunk store (`.chunk_store/`, override with `CHUNK_STORE_DIR`) is the temporary working store for uploaded PDF chunks and their embeddings during graph generation; cosine retrieval runs in Python. Atoms embed their own source snapshots, so the store is not needed at runtime. Cleanup is configurable (`archive`/`purge`), runs only after graph persistence succeeds, and never deletes data still referenced by an active graph.
- PostgreSQL stores ordinary LMS data and saved chat files.
- `.local_data/learning_history.sqlite3` stores conversation messages and the
  learning activity journal for each chat and document.
- Neo4j stores versioned knowledge graphs with topic, atom, and relationship records. Linear uploads publish atoms only. Knowledge-graph uploads publish the linear graph (atoms only) plus `CANDIDATE_PREREQUISITE_OF` candidates; after onboarding, the goal-relevant induced subgraph is drawn from those candidates. Topic and atom nodes carry `toc_order` so a published graph can be re-read in reading order.

## Setup

Copy `.env.example` to `.env`, fill in the database credentials and the API credentials for your selected provider, then install Python dependencies from the repository root with `uv sync`. Set `SOURCE=gapgpt` or `SOURCE=cloudflare` to choose the tutor and graph-generation API. Set `EMBEDDING_SOURCE` separately to `local`, `gapgpt`, or `cloudflare`; with `local`, `EMBEDDING_MODEL_NAME` points at a sentence-transformers model directory such as `models/bge-large-en-v1.5`. Every embedding model must produce 1,024 dimensions for the chunk store. Switching embedding models requires regenerating stored chunk embeddings. Keep real credentials in `.env`; do not add them to `.env.example`.

For the web server, follow `src/backend/server/README.md`. Its Node package and start script live in `src/backend/server/`.
After installing its dependencies, run `npm start` from `src/backend/server/`
and open `http://localhost:3000`.

### Local Neo4j

Neo4j Community 5.x runs locally without Docker. Download the Unix tarball,
unpack it, and set the initial password:

```bash
curl -fL -o neo4j.tar.gz https://dist.neo4j.org/neo4j-community-5.26.3-unix.tar.gz
tar -xzf neo4j.tar.gz
./neo4j-community-5.26.3/bin/neo4j-admin dbms set-initial-password 'localneo4j123'
./neo4j-community-5.26.3/bin/neo4j start
```

Neo4j 5 needs JDK 17 or 21; point `JAVA_HOME` at a JDK 17 install if your
default Java is newer. Then set `NEO4J_URI=bolt://localhost:7687`,
`NEO4J_USERNAME=neo4j`, and the same password in `.env`. The browser UI is at
`http://localhost:7474`, and `bin/neo4j status` reports whether the server is
running.

## Tests

Run the browser rendering tests after installing their development dependency:

```bash
cd src/frontend && npm ci && npm test
```

Run the tutor tests from the repository root:

```bash
.venv/bin/python -m pytest src/agent/process/tests -q
```

The graph pipeline tests need the pipeline package on the import path. The
`gate` and `settings` tests require live PostgreSQL/Neo4j credentials, so skip
them for an offline run:

```bash
PYTHONPATH=src/agent/gen_graph:src .venv/bin/python -m pytest \
  src/agent/gen_graph/knowledge_graph/tests -q -k 'not gate and not settings'
```
