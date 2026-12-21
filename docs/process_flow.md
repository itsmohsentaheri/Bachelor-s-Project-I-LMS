  # LMS Process Flow

  This document diagrams the full learning pipeline: PDF upload, graph/reading-path
  generation, knowledge-graph onboarding, chapter teaching, atom tests, chapter
  quizzes, question sourcing, storage, and API actions.

  **Rendered diagram:** [SVG](process_flow.svg) · [PNG](process_flow.png) · [Graphviz source](process_flow.dot)

  ![Full LMS process diagram](process_flow.svg)

  ---

  ## 1. End-to-end pipeline

  ```mermaid
  flowchart TD
      A["User selects PDF<br/>kind: textbook | lecture_notes<br/>mode: knowledge_graph | linear"] --> B["POST /api/process<br/>X-Job-Id, X-File-Name, X-File-Last-Modified"]
      B --> C{"Validate request"}
      C -->|bad kind/mode/name/size| C1["400/413/415 error<br/>job marked failed"]
      C -->|ok| D["SHA-256 content hash<br/>fingerprint = hash(metadata + contentHash)"]
      D --> E[".graph_jobs/&lt;fingerprint&gt;/<br/>upload.pdf<br/>job.json"]
      E --> F["Spawn process_graph.py<br/>--kind --name --mode"]
      F --> G["Preflight<br/>CSV chunk store<br/>optional PostgreSQL<br/>Neo4j<br/>LLM config"]
      G --> H["Stage 0: chunk_pdf.extract_chunks<br/>500 tokens, 50 overlap<br/>chunk_id = docid[:16]_p&lt;page&gt;_c&lt;n&gt;"]
      H --> I["Embed chunks in batches of 32<br/>vector_search.embed_many"]
      I --> J[("CSV chunk store<br/>.chunk_store/&lt;document_id&gt;.csv<br/>chunk_id, source_id, source_title,<br/>page_number, content, token_count,<br/>embedding (base64 float32)")]
      J --> K["Stage 1: syllabus_extract<br/>course.md"]
      K --> L["Stage 3: decompose<br/>tree.json"]
      L --> M["Stage 4: prereqs<br/>edges.json"]
      M --> N["Stage 5: atom_meta<br/>atoms.json"]
      N --> O{"mode"}
      O -->|linear| P["Stage 9: linear.run<br/>reading_path.json<br/>reading_path.csv"]
      O -->|knowledge_graph| Q["Stage 6: cross_branch<br/>cross_edges.json"]
      Q --> R["Stage 7: validate<br/>final_edges.json<br/>validation_report.json"]
      P --> S["Publish atoms to Neo4j<br/>mode = 'linear'<br/>no PREREQUISITE_OF edges"]
      R --> T["Publish graph to Neo4j<br/>mode = 'knowledge_graph'<br/>with PREREQUISITE_OF edges"]
      S --> U["Return reading_path.csv<br/>X-Document-Id = contentHash"]
      T --> V["review.export_nodes_csv<br/>graph.csv"]
      V --> W["Return graph.csv<br/>X-Document-Id = contentHash"]
      U --> X["Frontend stores documentId<br/>savedDocs + chat.documentId"]
      W --> X
      X --> Y["loadRoadmap()<br/>POST /api/agent/roadmap {action: roadmap}"]
  ```

  ---

  ## 2. Roadmap read path

  ```mermaid
  flowchart TD
      A["POST /api/agent/roadmap<br/>action = roadmap<br/>chat_id + document_id"] --> B["index.js validates route/action<br/>agent_chat.py validates chat_id"]
      B --> C["authorize_document(document_id)<br/>64-hex id + chunk CSV must exist"]
      C --> D["course.read(document_id, chat_id)"]
      D --> E["_load_graph(document_id)"]
      E --> F[("Neo4j<br/>latest frozen GraphVersion<br/>for source_id")]
      F --> G["Return version, course, mode,<br/>topics ordered by toc_order,<br/>prerequisites"]
      G --> H["_state()<br/>load/create course.json"]
      H --> I["Initialize atoms:<br/>status not_started, attempts 0,<br/>lesson null, score null, test null"]
      I --> J{"mode == linear?"}
      J -->|yes| K["opening_complete = true"]
      J -->|no| L["onboarding default:<br/>status not_started, messages [],<br/>profile {}, plan null"]
      K --> M["Initialize chapters from<br/>_chapters_for(state, graph)"]
      L --> M
      M --> N{"onboarding complete?"}
      N -->|yes| O["Use personalized plan chapters"]
      N -->|no| P["Use book order:<br/>group atoms by parent_topic"]
      O --> Q["_public()"]
      P --> Q
      Q --> R["Return course, mode,<br/>opening_complete, final_complete,<br/>onboarding, atoms, chapters,<br/>ready_for_final"]
  ```

  ---

  ## 3. Linear mode

  ```mermaid
  flowchart TD
      A["Linear document opened"] --> B["No onboarding<br/>opening quiz not used"]
      B --> C["Chapters = parent_topic groups<br/>in toc_order"]
      C --> D["Chapter 0 unlocked"]
      D --> E["Select first incomplete atom<br/>in the unlocked chapter"]
      E --> F["Teach atom"]
      F --> G["Atom test (3 questions)"]
      G --> H{"score >= 80?"}
      H -->|no| I["status needs_review<br/>retest allowed"]
      I --> G
      H -->|yes| J["status complete"]
      J --> K{"all atoms in chapter complete?"}
      K -->|no| E
      K -->|yes| L["Chapter quiz (5 questions)"]
      L --> M{"score >= 80?"}
      M -->|no| N["quiz_complete false<br/>retry chapter quiz"]
      N --> L
      M -->|yes| O["quiz_complete true<br/>next chapter unlocks"]
      O --> P{"more chapters?"}
      P -->|yes| E
      P -->|no| Q["ready_for_final = true"]
      Q --> R["Final quiz over whole document"]
  ```

  ---

  ## 4. Knowledge-graph mode onboarding

  ```mermaid
  flowchart TD
      A["Knowledge-graph document opened"] --> B{"onboarding.status"}
      B -->|not_started| C["POST /api/agent/roadmap<br/>action = onboarding_start"]
      C --> D["onboarding.start(graph, _complete)<br/>LLM asks the first question"]
      D --> E["messages += assistant question<br/>status = in_progress"]
      E --> F["User answers in onboarding card"]
      F --> G["POST /api/agent/roadmap<br/>action = onboarding_reply<br/>message = user answer"]
      G --> H["messages += user answer"]
      H --> I["onboarding.reply(graph, messages, _complete)<br/>LLM asks ONE next question<br/>or returns done + profile"]
      I --> J{"done?"}
      J -->|no| K["messages += assistant question"]
      K --> F
      J -->|yes| L["profile = {goals, needs, topics,<br/>prior_knowledge, time_budget, notes}"]
      L --> M["onboarding.build_plan(graph, profile, _complete)<br/>prune atoms by goals/needs,<br/>order survivors into chapters/phases"]
      M --> N["Validate atom_ids<br/>drop unknown/duplicate ids"]
      N --> O{"any valid chapters?"}
      O -->|no| P["Fallback: original book order<br/>skipped = []"]
      O -->|yes| N2["Keep prerequisites of selected atoms<br/>insert before their dependents"]
      N2 --> Q["Store plan.chapters + plan.skipped<br/>+ rationale"]
      P --> Q
      Q --> R["status = complete<br/>save course.json"]
      R --> S["Roadmap now shows personalized chapters"]
      S --> T["Same chapter flow as linear mode"]
  ```

  **Onboarding profile fields**

  | Field | Meaning |
  |---|---|
  | `goals` | What the learner wants to achieve |
  | `needs` | Practical needs, constraints, preferred style |
  | `topics` | Material they explicitly want to cover |
  | `prior_knowledge` | Starting level |
  | `time_budget` | Available study time |
  | `notes` | Anything else the agent captured |

  **Plan rules**

  - Only atom ids from the published graph are accepted.
  - Unknown or duplicate ids are dropped.
  - Pruning is driven by the learner's goals and needs from onboarding; atoms that do not serve those goals are skipped and listed in `plan.skipped` with a reason.
  - The prerequisites of every selected atom are kept (transitively) and inserted before their dependents, so no lesson has a gap.
  - If the plan is empty or no goals were captured, the original chapter order is used and nothing is skipped.
  - Atoms excluded by the plan cannot be taught.
  - The planner receives the graph's prerequisite edges as guidance.

  ---

  ## 5. Shared chapter teaching loop

  ```mermaid
  flowchart TD
      A["Select atom in unlocked chapter"] --> B{"chapters_mode?<br/>linear OR onboarding complete"}
      B -->|no| B1["Error: Finish onboarding first"]
      B -->|yes| C{"atom in personalized plan?<br/>knowledge-graph only"}
      C -->|no| C1["Error: atom not in personalized plan"]
      C -->|yes| D{"chapter unlocked?"}
      D -->|no| D1["Error: finish previous chapter quiz"]
      D -->|yes| E["teach(document_id, chat_id, node_id)"]
      E --> F["_source(atom)<br/>fetch up to 8 source chunks<br/>fallback vector search by title"]
      F --> G["LLM teaching agent<br/>explanation + worked example +<br/>recap + page citations<br/>no outside knowledge"]
      G --> H["Save draft; verify substantive<br/>source-grounded coverage before taught"]
      H --> I["Frontend auto-calls atom_test"]
      I --> J["test(document_id, chat_id, node_id)"]
      J --> K["_atom_questions()<br/>book-first question builder"]
      K --> L["Store test {id, questions}<br/>status = testing"]
      L --> M["User answers 3 MCQs"]
      M --> N["submit(...)"]
      N --> O["Score = round(100 * correct / total)"]
      O --> P{"score >= 80?"}
      P -->|no| Q["status needs_review<br/>attempts += 1<br/>clear test"]
      Q --> J
      P -->|yes| R["status complete<br/>attempts += 1<br/>clear test"]
      R --> S["update_user_path evidence"]
      S --> T{"all chapter atoms complete?"}
      T -->|no| A
      T -->|yes| U["chapter_quiz(chapter_title)"]
      U --> V["_chapter_questions()<br/>book-first, 5 questions"]
      V --> W["Store chapter quiz<br/>answer key server-side"]
      W --> X["User answers chapter quiz"]
      X --> Y["chapter_submit(...)"]
      Y --> Z{"score >= 80?"}
      Z -->|no| Z1["quiz_complete false<br/>clear quiz, retry"]
      Z1 --> U
      Z -->|yes| AA["quiz_complete true<br/>next chapter unlocks"]
      AA --> AB{"more chapters?"}
      AB -->|yes| A
      AB -->|no| AC["ready_for_final = true"]
  ```

  ### 5.1 Adaptive teaching (units, depth, expansion)

  ### Interactive unit tutoring (P0 foundation)

  The unit view offers an interactive lesson in English or Persian. The existing
  chapter planner still assigns depth using the weighted atom scores and grouping
  rules below. At generation time, a deterministic blueprint combines that depth,
  unit objectives, prerequisites, duration, and simple source/topic cues to select
  instructional components. The blueprint is included in the teacher prompt.

  The interactive session is saved in the existing `course.json` unit record.
  The backend presents a validated lesson section and a source-grounded question,
  then waits for an answer or a separately identified clarification request.
  Structured model feedback is validated before code changes the session. An
  incorrect, partial, or uncertain response stays on the section with a follow-up;
  a sufficiently confident correct response enables an explicit continue action.
  Completing these interactions does not award mastery: existing atom assessments
  and chapter-unlock rules remain authoritative. The session resumes on roadmap
  reload. Model-proposed misconceptions are recorded as suspected only with
  confidence of at least 0.7, active after two occurrences, and resolved after two
  correct follow-ups for the same atom. This is heuristic evidence, not a clinical
  or definitive diagnosis.

  `POST /api/agent/roadmap` accepts `interactive_start` (unit_id, language `fa` or
  `en`), `interactive_answer` / `interactive_clarify` (unit_id, answer), and
  `interactive_continue` (unit_id), alongside the existing `chat_id` and
  `document_id`. Responses contain the usual roadmap with a public `interactive`
  object per unit. Expected reasoning and diagnosis history stay server-side.
  No database migration or additional environment variable is required.

Interactive responses include `session_id`, `question_id`, and integer
`revision`. Answer, clarification, and continue requests must include those
three values and a client-generated `submission_id` (8–128 ASCII letters,
digits, underscores or hyphens). Every successful transition increments the
revision. Repeating the same submission and payload returns the current roadmap
and the original `interactive_receipt` without repeating the transition; reusing its ID with different data, targeting
another question, or using a stale revision returns HTTP 409 with code
`interactive_conflict`. A session retains up to 1,024 submission fingerprints
and compact receipts without eviction; once full, further new transitions fail
with `interactive_conflict`, while retained retries still succeed. Earlier sessions
may already have lost records under the former 100-entry policy; those cannot be
recovered. Old sessions without these fields receive deterministic legacy IDs and
revision zero on read, then persist them on their next successful update. Old
clients must reload the roadmap and send the new fields for interactive actions.

Before sending, the browser saves the complete pending request, including the
answer, in localStorage scoped by chat, document, unit and session; this survives
refresh and is shared by tabs on the same origin. Web Locks serialize creation
across tabs. A successful response clears the pending request; a failure keeps it
available for explicit retry or discard in the lesson UI. Discarding an uncertain
request can permit a later answer to be counted again. Browser storage and Web
Locks must be available; clearing browser data loses pending requests. Model calls
may run more than once concurrently, but only one matching transition is committed.

Course state operations use a per-course `course.lock` file and POSIX `flock`
around read/modify/write operations. Locks are process-released on termination;
distinct courses use different lock files. Atomic replacement protects readers
from partial JSON, and the file is flushed before replacement. Interactive starts
stage lesson and session changes and commit once after the first question succeeds.
Answer and continue model calls execute outside the lock and recheck revision
before committing. Existing sessions block lesson regeneration; rework therefore
requires an explicit future session-reset workflow. Pending atom tests are not
cleared by lesson regeneration. This locking assumes all writers use the course
stage and share a filesystem with working POSIX advisory locks.

  The language selector sends `fa` or `en` through the roadmap HTTP route to the
  Python agent. Both boundaries reject other explicit values. An omitted language
  on a new interactive session retains the existing English default; subsequent
  requests without a language use the persisted session value. A request that
  explicitly tries to change an existing session's language is rejected. Starting
  with a different language from an existing lesson creates a separate interactive
  lesson, preserving the original lesson and pending atom tests. Old sessions
  without a `lesson_key` continue using their original unit lesson.

  The selected or persisted teaching language controls the shared LLM gateway,
  including questions, diagnosis, feedback, hints, and clarification. The frontend
  also forwards the selected unit session's language for its legacy assessment,
  chapter quiz, document quiz, and expansion actions; atom/unit actions resolve an
  existing session language on the backend. When no teaching language is selected,
  unrelated workflows continue to use detected document language. Source retrieval
  still uses document language where it searches for textbook exercise headings.
  The renderer uses the session direction for the interactive panel and LTR for
  code and mathematical elements; its custom math renderer supports only a subset
  of LaTeX. Existing generated lessons and quizzes are not translated retroactively.

  Current limitations: the blueprint is advisory and its selection uses keyword
  heuristics rather than full semantic analysis; sections, not individual blueprint
  components, are the interaction checkpoints. The existing full-lesson path and
  assessment APIs remain available, and the generated lesson is still produced in
  one call. Remediation and source references rely on validated model text rather
  than verified claim-level citations. Language selection applies to this tutoring
  flow, not all existing quizzes or legacy expansions. Model failures return an
error and preserve the last saved session. Interactive starts and other legacy
course operations may hold their per-course lock during model calls; other
courses remain independent.

  Adaptive teaching keeps every atom and its independent assessment, but replaces
  "one atom = one lesson" with a two-stage system. It is on by default for both
  modes; `ADAPTIVE_TEACHING_ENABLED=0` restores the legacy single-atom path exactly.

  ```mermaid
  flowchart TD
      A["teaching_plan(chapter) or first teach(atom)"] --> B["Chapter analyzer<br/>importance, complexity, PageRank centrality,<br/>learner gap, learning value → S_atom"]
      B --> C["Grouping<br/>teaching order (topological),<br/>cosine similarity, priority spread,<br/>duration budget → Teaching Units"]
      C --> D["Planner<br/>S_unit = 0.60·max + 0.40·weighted_mean,<br/>depth (brief/standard/deep), minutes,<br/>validate coverage + version"]
      D --> E["Persist teaching_plans[chapter]<br/>and teaching_units[unit_id]"]
      E --> F["teach_unit(unit_id)"]
      F --> G["Retrieve verified document passages<br/>for each unit atom"]
      G --> H["Depth-aware Teacher Agent<br/>structured JSON lesson<br/>covers every atom"]
      H --> I["Validate structure, page references and<br/>per-atom substantive grounded coverage"]
      I --> J["Only verified atoms → taught;<br/>preserve unverified drafts and warnings"]
      J --> K["atom_test per atom (independent)"]
      K --> L["submit → per-atom score/status"]
      L --> M{"all unit atoms complete?"}
      M -->|yes| N["unit → complete"]
      M -->|no| O["unit stays in_progress"]
      L --> P{"atom score < 80 or needs_review?"}
      P -->|yes| Q["expand_atom(atom)<br/>targeted extra explanation<br/>other atoms untouched"]
  ```

  **Source provenance and teaching progress**

  PDF extraction records document provenance and preserves real page numbers. Graph imports
  retain their source references and create separate `graph_metadata` chunks without page
  numbers; these chunks are not textbook passages. Legacy chunk IDs matching the original
  PDF extraction pattern are recognized as document chunks, while graph-import IDs are
  recognized as metadata and other unmarked records remain `unknown`. Unknown and metadata
  records are excluded from instructional source retrieval, even if they contain a page
  number. No stored graph or chunk data is migrated destructively.

  Lessons use `source_grounded` provenance only when document passages and their cited page
  numbers are present and an independently structured coverage assessment confirms the
  atom's explanation and grounding. Invalid assessments fail closed. Partial lessons retain
  their drafts and warnings and advance only atoms with verified coverage. When no verified
  source is available, the stored lesson reports `insufficient_source`; knowledge-based
  teaching is not currently supported. Older course progress is not retroactively changed.

  **Depth rules**

  | Score | Depth | Structure |
  |---|---|---|
  | `< 0.35` | `brief` | definition, short explanation, one example, takeaway |
  | `0.35 – 0.65` | `standard` | motivation, explanation, examples, relationships, summary |
  | `≥ 0.65` | `deep` | motivation, full mechanism, formulas, worked examples, applications, mistakes, links |

  **Reuse and staleness**

  - A valid plan with the same `graph_version` and `profile_revision` is reused; roadmap reads never build plans.
  - A changed graph/profile rebuilds only when nothing in that chapter has started.
  - A started chapter keeps its active plan, marked `stale`, and is exposed as `stale: true`.
  - `force` rebuilds only before a chapter starts; completed work is never reset.

  ---

  ## 6. Question sourcing: book first, generated second

  ```mermaid
  flowchart TD
      A["build_questions(source_text, book_text,<br/>complete_fn, count, topic_title)"] --> B["find_book_questions(book_text)<br/>extract numbered exercises,<br/>question sentences, numbered items"]
      B --> C{"candidates found?"}
      C -->|no| G["Generate from book text only"]
      C -->|yes| D["LLM assessment agent<br/>choose up to count questions<br/>copy stems verbatim<br/>write options A-D from book text"]
      D --> E["Validate each stem:<br/>normalized stem must match a candidate"]
      E --> F{"enough book questions?"}
      F -->|yes| H["Return questions<br/>origin = book"]
      F -->|no| G
      G --> I["LLM generates questions<br/>using ONLY source_text<br/>origin = generated"]
      I --> J["Validate A-D options + answer"]
      H --> K["Return up to count questions"]
      J --> K
  ```

  **Question sources by step**

  | Step | Preferred source | Fallback |
  |---|---|---|
  | Atom test | Book questions from the chapter's passages + exercise sections | Generated from the atom's book text |
  | Chapter quiz | Book questions from the whole chapter + exercise sections | Generated from the chapter's book text |
  | Final quiz | Book questions from each whole-document text slice | Generated from the slice when book questions are insufficient |

  **Extraction heuristics**

  - Numbered questions: `1. ...?`, `a) ...?`
  - Question sentences ending in `?`
  - Numbered items starting with exercise verbs: `Explain`, `Describe`, `Calculate`, `Compare`, `What`, `Why`, `How`, etc.
  - Text following headings such as `Exercises`, `Review Questions`, `Problems`, `Practice Questions`
  - Duplicate questions are removed case/whitespace-insensitively.

  ---

  ## 7. Sequence diagram

  ```mermaid
  sequenceDiagram
      autonumber
      participant U as User
      participant F as Frontend app.js
      participant N as Node index.js
      participant P as Python agent_chat.py
      participant C as course stage
      participant Q as book_questions/onboarding
      participant L as LLM
      participant PG as PostgreSQL
      participant NE as Neo4j
      participant FS as .agent_chats / .graph_jobs

      U->>F: Select PDF + mode + course name
      F->>N: POST /api/process
      N->>N: validate, hash, create .graph_jobs workdir
      N->>P: spawn process_graph.py
      P->>PG: store chunks + embeddings
      P->>L: syllabus, decompose, metadata
      alt linear
          P->>FS: reading_path.json + CSV
          P->>NE: store atoms (mode=linear)
      else knowledge_graph
          P->>L: prerequisites, cross-branch, validation
          P->>NE: store graph (mode=knowledge_graph)
          P->>FS: graph.csv
      end
      P-->>N: CSV + X-Document-Id
      N-->>F: CSV download
      F->>N: POST /api/agent/roadmap {action: roadmap}
      N->>P: roadmap request
      P->>NE: load latest frozen graph
      P->>FS: load/create course.json
      P-->>F: roadmap JSON
      alt knowledge_graph and onboarding not complete
          F->>N: onboarding_start
          N->>P: onboarding_start
          P->>L: first question
          P-->>F: onboarding message
          loop until profile ready
              F->>N: onboarding_reply {message}
              N->>P: onboarding_reply
              P->>L: next question or done
              P-->>F: message or complete
          end
          P->>L: build personalized plan
          P->>FS: save plan
      end
      F->>N: teach {node_id}
      N->>P: teach
      P->>PG: fetch atom chunks
      P->>L: write lesson
      P->>FS: save lesson
      F->>N: atom_test {node_id}
      N->>P: atom_test
      P->>PG: fetch chapter/atom passages
      P->>Q: extract book questions
      P->>L: select/convert or generate
      P->>FS: save test
      P-->>F: public test (no answers)
      F->>N: atom_submit {test_id, answers}
      N->>P: atom_submit
      P->>FS: score, save, clear test
      P-->>F: result + review
      F->>N: chapter_quiz {chapter}
      N->>P: chapter_quiz
      P->>L: build 5-question chapter quiz
      P->>FS: save quiz
      P-->>F: public quiz
      F->>N: chapter_submit {quiz_id, answers}
      N->>P: chapter_submit
      P->>FS: score, unlock next chapter
      P-->>F: updated roadmap
  ```

  ---

  ## 8. State and storage

  ```mermaid
  flowchart LR
      subgraph CSVChunkStore["CSV chunk store"]
          BC[".chunk_store/&lt;document_id&gt;.csv<br/>chunk_id, source_id, source_title,<br/>page_number, content, token_count,<br/>embedding (base64 float32)"]
      end
      subgraph Neo4j
          GV["GraphVersion<br/>version, status, course, kind, mode,<br/>source_id, created_at, frozen_at"]
          TP["Topic<br/>graph_version, title, toc_order"]
          AT["Atom<br/>node_id, graph_version, title,<br/>learning_objective, parent_topic,<br/>source_ref, toc_order, ..."]
          PR["PREREQUISITE_OF<br/>confidence, rationale, origin"]
          GV --> TP
          TP --> AT
          AT --> PR
      end
      subgraph Filesystem
          JOB[".graph_jobs/&lt;fingerprint&gt;/<br/>upload.pdf, job.json, graph_work/"]
          CHAT[".agent_chats/&lt;chat_id&gt;/<br/>user_path.json"]
          DOC[".agent_chats/&lt;chat_id&gt;/documents/&lt;document_id&gt;/<br/>course.json<br/>quiz-&lt;id&gt;.json (temporary)<br/>quiz.md<br/>final-quiz.md"]
          CHAT --> DOC
      end
      BC --> AT
      JOB --> BC
      JOB --> GV
  ```

  **`course.json` shape**

  ```json
  {
    "opening_complete": true,
    "final_complete": false,
    "onboarding": {
      "status": "complete",
      "messages": [{"role": "assistant", "content": "..."}],
      "profile": {
        "goals": ["..."],
        "needs": ["..."],
        "topics": ["..."],
        "prior_knowledge": "...",
        "time_budget": "...",
        "notes": "..."
      },
      "plan": {
        "chapters": [{"title": "...", "atom_ids": ["..."], "why": "..."}],
        "skipped": [{"atom_id": "...", "title": "...", "chapter": "...", "reason": "..."}],
        "kept_prerequisites": ["..."],
        "rationale": "..."
      }
    },
    "chapters": {
      "<chapter title>": {
        "index": 0,
        "quiz": null,
        "quiz_complete": false,
        "score": null,
        "attempts": 0
      }
    },
    "atoms": {
      "<node_id>": {
        "status": "not_started | taught | testing | complete | needs_review",
        "attempts": 0,
        "lesson": null,
        "score": null,
        "test": null,
        "unit_id": "unit_01_01 | null",
        "expansions": []
      }
    },
    "teaching_plans": {
      "<chapter title>": {
        "plan_version": 1,
        "graph_version": 7,
        "chapter_id": "chapter_01",
        "chapter_title": "Chapter 1",
        "strategy": "adaptive | fallback | separate",
        "status": "ready | fallback | stale",
        "profile_revision": "9f2c1a...",
        "metrics": {"mean_priority": 0.61, "max_priority": 0.91, "chapter_priority": 0.70},
        "units": [
          {
            "unit_id": "unit_01_01",
            "order": 1,
            "title": "Probability Prediction",
            "atom_ids": ["atom_001", "atom_002"],
            "teaching_depth": "deep",
            "priority_score": 0.82,
            "estimated_minutes": 15,
            "assessment_policy": "per_atom",
            "content_structure": ["Motivation", "Detailed definition"],
            "grouping_rationale": "...",
            "optional_enrichment": false
          }
        ],
        "total_estimated_minutes": 23,
        "time_budget": {"available_minutes": null, "exceeded": false}
      }
    },
    "teaching_units": {
      "unit_01_01": {
        "status": "not_started | in_progress | complete",
        "lesson": null,
        "attempts": 0,
        "expanded": false,
        "expansions": 0,
        "started_at": null,
        "completed_at": null
      }
    }
  }
  ```

  Old `course.json` files load unchanged: `teaching_plans` and `teaching_units`
  are added with `setdefault`, and legacy string lessons still render.

  ---

  ## 9. API actions

  | Route | Action | Purpose |
  |---|---|---|
  | `POST /api/process` | — | Upload PDF, choose `knowledge_graph` or `linear` |
  | `POST /api/agent/roadmap` | `roadmap` | Read course state |
  | `POST /api/agent/roadmap` | `onboarding_start` | Ask the first onboarding question |
  | `POST /api/agent/roadmap` | `onboarding_reply` | Continue onboarding with `message` |
  | `POST /api/agent/roadmap` | `onboarding_build` | Rebuild the plan from an existing profile |
  | `POST /api/agent/roadmap` | `teaching_plan` | Ensure/reuse the chapter's teaching plan (`chapter`, optional `force`) |
  | `POST /api/agent/roadmap` | `teach_unit` | Generate the depth-aware lesson for `unit_id` (`chapter`, optional `force`) |
  | `POST /api/agent/roadmap` | `expand_atom` | Targeted extra explanation for a weak `node_id` (`reason`) |
  | `POST /api/agent/roadmap` | `teach` | Legacy-compatible: resolves the atom's unit and teaches it |
  | `POST /api/agent/roadmap` | `atom_test` | Create the atom test |
  | `POST /api/agent/roadmap` | `atom_submit` | Grade the atom test |
  | `POST /api/agent/roadmap` | `chapter_quiz` | Create the chapter quiz |
  | `POST /api/agent/roadmap` | `chapter_submit` | Grade the chapter quiz |
  | `POST /api/agent/quiz` | `quiz_generate` | Opening quiz (legacy; not used by chapter flow) |
  | `POST /api/agent/quiz` | `quiz_submit` | Grade opening quiz |
  | `POST /api/agent/quiz` | `final_quiz_generate` | Final quiz after `ready_for_final` |
  | `POST /api/agent/quiz` | `final_quiz_submit` | Grade final quiz |
  | `GET /api/agent/quiz-report` | `kind=opening\|final` | Download `quiz.md` / `final-quiz.md` |
  | `POST /api/agent/graph` | `graph` | Read graph for the graph viewer |
  | `POST /api/agent/chat` | — | Tutor chat with tool calls |

  ---

  ## 10. Status transitions

  ```mermaid
  stateDiagram-v2
      [*] --> not_started
      not_started --> taught: teach()
      taught --> testing: test()
      testing --> complete: submit(score >= 80)
      testing --> needs_review: submit(score < 80)
      needs_review --> testing: test()
      complete --> taught: teach() (rework)
      complete --> testing: test() (retest)
  ```

  **Chapter states**

  | State | Meaning |
  |---|---|
  | `locked` | Previous chapter's quiz not passed |
  | `unlocked` | Teaching and atom tests allowed |
  | `complete` | Every atom in the chapter is complete |
  | `quiz_ready` | Chapter quiz can be generated |
  | `quiz_complete` | Chapter quiz passed; next chapter unlocks |

  **Teaching-unit states**

  | State | Meaning |
  |---|---|
  | `not_started` | No unit lesson yet |
  | `in_progress` | Lesson written; at least one atom is not complete |
  | `complete` | Every atom in the unit is complete |
  | `stale` (plan) | Graph version or learner profile changed after the chapter started |

  ---

  ## 11. Security and limits

  - `document_id` must be a 64-character lowercase hex SHA-256.
  - `chat_id` must match `[A-Za-z0-9_-]{8,80}`.
  - Every roadmap/quiz action re-runs `authorize_document(document_id)`.
  - The model cannot choose another chat, document, or filesystem path.
  - Answer keys stay server-side; public test payloads contain no `answer`.
  - Quiz answer-key files are deleted after grading.
  - `course.json` writes are atomic: temp file + `os.replace`.
  - Upload PDFs are limited to 20 MB; graph jobs time out after 45 minutes.
  - `course.json` learning log and evidence lists are capped.
