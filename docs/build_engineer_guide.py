from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'docs' / 'engineer-onboarding.pdf'
NAVY = colors.HexColor('#14213a')
TEAL = colors.HexColor('#087f83')
INK = colors.HexColor('#25344a')
MUTED = colors.HexColor('#617187')
PALE = colors.HexColor('#edf6f5')
LINE = colors.HexColor('#dbe4ed')
font_dir = Path('C:/Windows/Fonts')
if (font_dir / 'arial.ttf').exists() and (font_dir / 'arialbd.ttf').exists():
    pdfmetrics.registerFont(TTFont('Guide', str(font_dir / 'arial.ttf')))
    pdfmetrics.registerFont(TTFont('GuideBold', str(font_dir / 'arialbd.ttf')))
    pdfmetrics.registerFontFamily('Guide', normal='Guide', bold='GuideBold', italic='Guide', boldItalic='GuideBold')
else:
    pdfmetrics.registerFontFamily('Guide', normal='Helvetica', bold='Helvetica-Bold', italic='Helvetica-Oblique', boldItalic='Helvetica-BoldOblique')
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='KickerX', fontName='Helvetica-Bold', fontSize=9, leading=13, textColor=TEAL, spaceAfter=8))
styles.add(ParagraphStyle(name='TitleX', fontName='Helvetica-Bold', fontSize=31, leading=36, textColor=NAVY, spaceAfter=15))
styles.add(ParagraphStyle(name='LeadX', fontName='Helvetica', fontSize=13, leading=20, textColor=MUTED, spaceAfter=15))
styles.add(ParagraphStyle(name='SectionX', fontName='Helvetica-Bold', fontSize=20, leading=25, textColor=NAVY, spaceAfter=10))
styles.add(ParagraphStyle(name='SubX', fontName='Helvetica-Bold', fontSize=11, leading=15, textColor=TEAL, spaceBefore=9, spaceAfter=4))
styles.add(ParagraphStyle(name='BodyX', fontName='Helvetica', fontSize=9.2, leading=14, textColor=INK, spaceAfter=6))
styles.add(ParagraphStyle(name='SmallX', fontName='Helvetica', fontSize=8.1, leading=11.5, textColor=INK))
styles.add(ParagraphStyle(name='MonoX', fontName='Courier', fontSize=8.1, leading=12, textColor=INK, leftIndent=8, spaceBefore=2, spaceAfter=5))
styles.add(ParagraphStyle(name='CardX', fontName='Helvetica', fontSize=9.1, leading=14, textColor=INK, leftIndent=10, rightIndent=10, spaceBefore=7, spaceAfter=7))
if 'Guide' in pdfmetrics.getRegisteredFontNames():
    for style_name in ('KickerX', 'TitleX', 'SectionX', 'SubX'):
        styles[style_name].fontName = 'GuideBold'
    for style_name in ('LeadX', 'BodyX', 'SmallX', 'CardX'):
        styles[style_name].fontName = 'Guide'


def paragraph(text, style='BodyX'):
    return Paragraph(text, styles[style])


def title(kicker, heading, intro):
    return [paragraph(kicker.upper(), 'KickerX'), paragraph(heading, 'SectionX'), paragraph(intro, 'LeadX')]


def sub(heading, text):
    return [paragraph(heading, 'SubX'), paragraph(text)]


def callout(text):
    table = Table([[paragraph(text, 'CardX')]], colWidths=[170 * mm])
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), PALE), ('LINEBEFORE', (0, 0), (0, 0), 3, TEAL), ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
    return table


def code(text):
    return paragraph(text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\n', '<br/>').replace(' ', '&nbsp;'), 'MonoX')


def grid(rows, widths=(43 * mm, 127 * mm)):
    data = [[paragraph(left, 'SmallX'), paragraph(right, 'SmallX')] for left, right in rows]
    table = Table(data, colWidths=widths, repeatRows=0, hAlign='LEFT')
    table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#f6f9fb')]), ('LINEBELOW', (0, 0), (-1, -1), .4, LINE), ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
    return [table]


def footer(canvas, doc):
    canvas.setStrokeColor(LINE)
    canvas.line(20 * mm, 18 * mm, 190 * mm, 18 * mm)
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, 12 * mm, 'LMS  /  ENGINEERING FIELD GUIDE')
    canvas.drawRightString(190 * mm, 12 * mm, f'{doc.page:02d}')


doc = BaseDocTemplate(str(OUTPUT), pagesize=(210 * mm, 297 * mm), leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=24 * mm, title='LMS Engineer Onboarding Guide', author='LMS project')
doc.addPageTemplates(PageTemplate(id='guide', frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=footer))
story = []

story += [Spacer(1, 29 * mm), paragraph('BACHELOR PROJECT  /  ENGINEERING', 'KickerX'), paragraph('Build the path.<br/>Understand the system.', 'TitleX'), paragraph('An engineer’s guide to the AI-powered learning management system: from a source PDF to a personalized, mastery-based course.', 'LeadX'), Spacer(1, 8 * mm), callout('<b>Start here.</b> Set up the services, run the app, trace one request, and make your first small change with confidence.'), Spacer(1, 20 * mm), grid([('<b>01 / FIRST RUN</b>', 'Environment, services, configuration and smoke test'), ('<b>02 / SYSTEM MAP</b>', 'Architecture, pipeline, storage and learning flow'), ('<b>03 / WORKING GUIDE</b>', 'Entry points, tests, troubleshooting and next steps')]), Spacer(1, 22 * mm), paragraph('Repository snapshot  |  19 December 2026<br/>Based on the project presentation source and repository implementation.', 'SmallX'), PageBreak()]

story += title('01  /  Orientation', 'What are we building?', 'The project turns educational material into a structured course and guides a learner through it.')
story += sub('The core journey', 'A learner uploads a PDF or imports a graph. The system builds learning atoms, chooses a learning path, teaches from available source passages, tests each atom, and unlocks progress chapter by chapter.')
story += grid([('<b>Knowledge graph</b>', 'Builds candidate prerequisite relationships. An onboarding interview captures learner goals; the resulting plan selects relevant atoms and their prerequisites.'), ('<b>Linear path</b>', 'Preserves the source document’s reading order. Both modes use the same chapter teaching and assessment loop.'), ('<b>Learning atom</b>', 'A small concept with an objective and metadata. Related atoms can be taught together in a teaching unit, but are assessed individually.'), ('<b>Grounding</b>', 'Source chunks and page references support lessons and assessment. Book questions are preferred where usable.')])
story += [Spacer(1, 10), callout('<b>Key distinction:</b> The learner’s onboarding interview personalizes a course. This document is the engineer onboarding guide.'), Spacer(1, 10)]
story += sub('First hour', '1. Configure services and start the server.  2. Check storage status.  3. Upload a small permitted PDF and follow one course.  4. Trace its API request and inspect the matching persisted state.')
story += [PageBreak()]

story += title('02  /  First run', 'Get the app running', 'Commands below use PowerShell on Windows and run from the repository root unless noted.')
story += sub('1. Prepare dependencies', 'Install Node.js, Python 3.12 or newer, and uv. Provide reachable PostgreSQL and Neo4j databases plus credentials for your selected model and embedding providers.')
story += [code('Copy-Item .env.example .env\nuv sync\nSet-Location src/backend/server\nnpm install\nnpm start')]
story += [callout('<b>Current setup caveat:</b> In this repository snapshot, <font name="Courier">uv sync</font> can fail because the project package layout does not match the configured build backend. If so, run <font name="Courier">uv sync --no-install-project</font> from the root to install dependencies without building the project. A stale lockfile may need updating. Dependencies, including PyTorch, can be large.'), Spacer(1, 8)]
story += sub('2. Configure the root .env', 'Set <font name="Courier">DATABASE_URL</font> and <font name="Courier">NEO4J_URI</font>, <font name="Courier">NEO4J_USERNAME</font>, <font name="Courier">NEO4J_PASSWORD</font>, and <font name="Courier">NEO4J_DATABASE</font>. Choose <font name="Courier">SOURCE</font> and configure the selected text provider. Choose <font name="Courier">EMBEDDING_SOURCE</font> independently and configure its provider or local model. See <font name="Courier">.env.example</font> for names; never commit credentials.')
story += sub('3. Verify the application', 'Open http://localhost:3000 and confirm the storage status says PostgreSQL and Neo4j are connected. Upload a small PDF, choose an output mode, enter a course name, and build. Watch progress; then open the roadmap and begin the course.')
story += [PageBreak()]

story += title('03  /  Architecture', 'Follow the request', 'The browser talks to a Node server. Node validates and dispatches requests to Python workers and external services.')
story += grid([('<b>Browser</b>', 'Static HTML, CSS and ordered JavaScript in src/frontend/. Upload, chat, graph, roadmap, onboarding and assessments.'), ('<b>Node HTTP server</b>', 'src/backend/server/index.js and routes.js serve static assets, validate routes, handle uploads and launch Python workers.'), ('<b>Graph worker</b>', 'process_graph.py orchestrates PDF processing and graph generation in src/agent/gen_graph/knowledge_graph/.'), ('<b>Tutor worker</b>', 'agent_chat.py and agent_tools.py bridge API requests to onboarding, course actions, quiz and scoped tools under src/agent/process/.'), ('<b>External services</b>', 'PostgreSQL, Neo4j, and the configured text/embedding providers support persistence, graph access and model calls.')])
story += sub('Trace an upload', 'UI sends POST /api/process → Node records progress and launches process_graph.py → Python chunks, embeds, builds and publishes → Node returns a CSV and the UI fetches the course.')
story += sub('Trace a teaching action', 'UI sends POST /api/agent/roadmap → Node invokes agent_chat.py → course stage loads the graph and chat-scoped state → action result updates the roadmap and persisted course state.')
story += [Spacer(1, 7), callout('<b>Request boundaries:</b> Validate behavior at the HTTP route, worker adapter, domain action and persistence boundary. The browser never directly connects to the databases.'), PageBreak()]

story += title('04  /  Pipeline and learning', 'From pages to progress', 'Use the stage directories to connect the presentation’s concepts to implementation.')
story += grid([('<b>00 / Ingest</b>', 'Extract and chunk the PDF, create embeddings, and write document-scoped CSV chunks.'), ('<b>01–05 / Structure</b>', 'Extract syllabus and topics, retrieve source text, decompose into atoms, infer prerequisites and enrich metadata.'), ('<b>06–08 / Publish</b>', 'Consider cross-branch links, validate, and publish the graph and candidate relationships to Neo4j.'), ('<b>09 / Linear</b>', 'Walk the structure in source order and export a sequential reading path.'), ('<b>Onboard</b>', 'For knowledge-graph mode, gather goals and build a plan that preserves prerequisites. Excluded atoms are recorded with reasons.'), ('<b>Teach &amp; assess</b>', 'Plan teaching units, generate source-grounded lessons, test atoms, review below-threshold work, and gate chapters with quizzes.')])
story += [Spacer(1, 12), callout('<b>Import limitation:</b> A graph-only import creates short source chunks from node titles and objectives; it does not contain the original textbook. Page 1 is a placeholder. Use PDF processing for book-grounded lessons.'), Spacer(1, 10)]
story += sub('Mastery invariant', 'Each atom is assessed independently; a score of at least 80% completes it. A unit completes when its atoms pass; chapter quizzes gate later chapters, and the final quiz follows the completed chapter sequence.')
story += [PageBreak()]

story += title('04A  /  Agent responsibilities', 'What each agent does', '“Agent” describes a role in the workflow; these roles are implemented as Python stages and model calls, not necessarily separate running services.')
story += grid([('<b>Syllabus &amp; decomposition</b>', 'Read extracted material, infer the course outline, and break topics into a hierarchy of smaller concepts. Structured results are checked and checkpointed.'), ('<b>Relationships &amp; metadata</b>', 'Infer local and cross-branch prerequisites; enrich atoms with objectives, difficulty, time, type and source references. Validation checks the resulting graph.'), ('<b>Onboarding planner</b>', 'Ask goal-focused questions using course context, merge the learner profile and create a goal-aware plan. Code validates selected IDs and retains prerequisites.'), ('<b>Adaptive planner</b>', 'Combine model suggestions with code-owned scoring, prerequisite order and grouping rules. Create teaching units and select brief, standard or deep teaching depth.'), ('<b>Teacher</b>', 'Retrieve the unit’s source passages and produce a structured, depth-aware lesson. If needed, offer targeted expansion for an individual weak atom.'), ('<b>Assessment</b>', 'Extract usable book questions first; use generation grounded in source text as a fallback. Build atom, chapter and final assessments and record results.'), ('<b>Chat tutor</b>', 'Respond to learner questions and use the backend’s allowed tools for scoped graph, source and progress access where appropriate.')])
story += [Spacer(1, 8), callout('<b>Engineering principle:</b> Model output is probabilistic. The surrounding code validates, retries or falls back, controls tool access, and owns persistence and progression decisions.'), PageBreak()]

story += title('04B  /  Graph-generation files', 'A job on disk', 'A normal web upload creates a resumable working directory. Names below are relative to the repository root.')
story += [code('.graph_jobs/<fingerprint>/\n  upload.pdf              job.json\n  graph-generation.txt    graph.csv or reading_path.csv\n  graph_work/\n    course.md             reading_path.json\n    completed/            llm_cache/\n    checkpoints/          tree.json, edges.json, atoms.json, ...')]
story += grid([('<b>upload.pdf / job.json</b>', 'The server stores input bytes and a job manifest. A matching fingerprint lets it find prior work; metadata and content both contribute to that fingerprint.'), ('<b>course.md</b>', 'Extracted course objective and numbered roots, used to seed the decomposition stage.'), ('<b>tree.json</b>', 'Checkpointed hierarchical decomposition of the course into topics and atoms.'), ('<b>edges.json / atoms.json</b>', 'Local prerequisite candidates and enriched atoms with objectives, metadata and source references.'), ('<b>cross_edges.json</b>', 'Additional prerequisite candidates that connect concepts across branches.'), ('<b>final_edges.json / validation_report.json</b>', 'Validated combined relationships and quality or coverage findings, created in the knowledge-graph workflow.'), ('<b>completed/ / llm_cache/</b>', 'Stage completion markers and cached model responses support resuming and reduce repeated work.')])
story += [PageBreak()]

story += title('04C  /  Outputs and logs', 'What leaves the job', 'Intermediate files explain how the course was produced; the database and download are separate outputs.')
story += grid([('<b>graph.csv</b>', 'Knowledge-graph export: one row per atom, with metadata, prerequisites, dependents and source chunk IDs. Returned to the browser as &lt;course&gt;-graph.csv.'), ('<b>reading_path.json / reading_path.csv</b>', 'Stage 9’s sequential representation and the linear-mode download. reading_path.json is under graph_work/; the CSV is at the job root for linear output.'), ('<b>graph-generation.txt</b>', 'Per-job stage timing and progress log. Use the graph-log endpoint or download link for diagnosis; avoid sharing sensitive source data or credentials.'), ('<b>.chunk_store/&lt;document_id&gt;.csv</b>', 'Document-scoped chunk text, source and page metadata, and embeddings used by retrieval. It is shared by the later learning workflow.'), ('<b>Neo4j graph version</b>', 'Published GraphVersion, Topic and Atom records. Knowledge-graph generation stores candidate prerequisites separately; onboarding chooses the learner-relevant subset.'), ('<b>PostgreSQL chat_files</b>', 'Saved upload and generated file bytes for valid chat IDs. Browser links reference the server’s file endpoint.')])
story += [Spacer(1, 9), callout('<b>Optional review tooling:</b> The separate human-review path can write nodes.csv, graph.mmd, review_edits.json, reviewed_atoms.json and reviewed_edges.json. The standard web upload does not run that review workflow; do not expect these files on every job.'), PageBreak()]

story += title('04D  /  Learner files', 'Where the tutor remembers', 'The generation job creates shared course content. Learner state is scoped separately by chat and document.')
story += [code('.agent_chats/<chat_id>/\n  user_path.json\n  documents/<document_id>/\n    course.json\n    quiz-<id>.json        quiz.md        final-quiz.md')]
story += grid([('<b>course.json</b>', 'The main course state: onboarding conversation, profile and plan; chapter and atom status; lesson and assessment state; adaptive teaching plans and units.'), ('<b>user_path.json</b>', 'Backend-owned, chat-scoped learner evidence and progress used by the tutor tools. It is separate from the document-specific course state.'), ('<b>quiz-&lt;id&gt;.json</b>', 'Temporary server-side quiz session, including the answer key. The public quiz response omits answers; the temporary file is deleted after assessment.'), ('<b>quiz.md / final-quiz.md</b>', 'Generated learner-facing assessment reports with scores and feedback, when those quiz flows are used. Not every course produces both reports.'), ('<b>Browser state</b>', 'Chat metadata, selected document, drafts and view preferences are kept in the browser. Server-side learner files and browser storage have different lifetimes.')])
story += [Spacer(1, 8), callout('<b>Handle with care:</b> These files may contain learner answers, source text, model output or answer keys. Use sanitized examples and approved storage when debugging or sharing.'), PageBreak()]

story += title('04E  /  Agent execution', 'Follow one learning turn', 'The system is request-driven: each action loads context and state, does bounded work, persists results, and returns a public response.')
story += grid([('<b>1 / Start</b>', 'The browser sends onboarding_start or onboarding_reply with the chat and document IDs. The backend validates scope before dispatch.'), ('<b>2 / Gather context</b>', 'Onboarding reads the course outline and source excerpts, asks one question at a time, and accumulates goals, prior knowledge, time and topic preferences.'), ('<b>3 / Build plan</b>', 'The model proposes relevant coverage. Code rejects unknown or duplicate IDs, keeps prerequisites and falls back to the full course if a usable plan cannot be built.'), ('<b>4 / Teach</b>', 'The adaptive planner groups related atoms; the teacher retrieves source passages and generates a lesson. Plans and lessons are saved in course.json.'), ('<b>5 / Assess</b>', 'The assessment flow selects book-first questions or generates grounded alternatives, scores submitted answers and updates atom and chapter state.'), ('<b>6 / Continue</b>', 'Roadmap reads return current public progress. Chapter quiz results gate the next chapter; a final assessment follows completion.')])
story += [Spacer(1, 9), callout('<b>Tools are controlled by the backend.</b> src/agent/tools/ defines tool contracts; src/backend/server/agent_tools.py enforces the allowlist and document scope. Tool availability can be restricted with AGENT_ALLOWED_TOOLS.'), PageBreak()]

story += title('04F  /  Debugging examples', 'Trace the evidence', 'Use the stage boundary and artifacts to find the cause before changing prompts or resetting state.')
story += sub('A PDF fails during graph generation', 'Start with the UI progress stage and graph-generation.txt. Check job.json, then inspect the relevant graph_work checkpoint and completed marker. Confirm provider configuration and source chunks before retrying. Retain the job directory if you want the resume path.')
story += sub('The learner sees an unexpected roadmap', 'Identify the document ID and chat ID. Read the published graph and candidate relationships, then inspect onboarding.profile, onboarding.plan, skipped entries and chapter state in that chat’s course.json. The plan is learner-specific; the underlying generated graph is shared.')
story += sub('A lesson or assessment looks wrong', 'Trace the atom’s source chunk IDs to the CSV chunk store, then inspect the lesson or active test in course.json. Check question origin and the book-first extraction path. Reproduce with a safe document and a focused test before changing generation logic.')
story += sub('An import has little source context', 'Imported graph nodes generate short synthetic source chunks from their titles and objectives. They are not a substitute for textbook passages; process the original PDF when book grounding is required.')
story += [Spacer(1, 8), callout('<b>Avoid manual state edits as a first step.</b> Check the matching API action, stage tests, logs and identifiers; preserve reproducible evidence before altering generated files.'), PageBreak()]

story += title('05  /  Data ownership', 'Know where state lives', 'A document ID ties together generated content, graph records and learner actions. A chat ID scopes learner progress.')
story += grid([('<b>CSV chunk store</b>', '.chunk_store/&lt;document_id&gt;.csv holds source text, page references and embeddings. CHUNK_STORE_DIR can override the location.'), ('<b>Neo4j</b>', 'Versioned course graphs, atoms, topics and candidate prerequisite relationships. Goal-based planning uses the relevant induced subgraph.'), ('<b>PostgreSQL</b>', 'Ordinary LMS data and persisted source/result files; stored_files.py uses the chat_files table.'), ('<b>Local work files</b>', '.graph_jobs/ keeps resumable pipeline work; .graph_imports/ contains import exports; .agent_chats/ holds per-chat learner state.'), ('<b>Browser</b>', 'localStorage keeps workspace and chat metadata. IndexedDB can retain local file copies as a fallback; browser data is profile-specific.')])
story += [Spacer(1, 12), callout('<b>Embedding constraint:</b> The chunk store expects 1,024-dimensional embeddings. Changing embedding models requires regenerating stored embeddings. Confirm provider settings before processing.'), Spacer(1, 10)]
story += sub('Traceability checklist', 'Capture the document ID, chat ID, output mode, failing action, relevant progress stage and sanitized error. Do not paste .env values, API keys, database URLs or learner content into shared logs.')
story += [PageBreak()]

story += title('06  /  Code navigation', 'Where should I look?', 'Start at the user-visible behavior, then follow the matching route and worker.')
story += grid([('<b>Frontend</b>', 'src/frontend/index.html and styles.css; scripts/workspace-state.js, course-data.js, course-rendering.js, assessments.js and chat-and-uploads.js.'), ('<b>Routes &amp; workers</b>', 'src/backend/server/routes.js, index.js, process_graph.py, agent_chat.py, agent_tools.py and check_database.py.'), ('<b>Graph stages</b>', 'src/agent/gen_graph/knowledge_graph/stages/ has numbered stage directories and local READMEs. chunk_store.py owns CSV-backed retrieval.'), ('<b>Onboarding</b>', 'src/agent/process/stages/stage_00_onboarding/onboarding.py builds the learner profile and personalized plan.'), ('<b>Course &amp; tests</b>', 'src/agent/process/stages/stage_02_03_course.py, stage_02_adaptive_teaching/ and stage_03_assessment/.'), ('<b>Documentation</b>', 'README.md, src/backend/server/README.md, src/frontend/README.md, src/agent/process/README.md and docs/process_flow.md.')])
story += [Spacer(1, 10), callout('<b>First change exercise:</b> Trace a roadmap or onboarding action from its button to the API call, route, Python dispatcher and persisted course state. Make a small UI improvement, then verify the matching flow.'), PageBreak()]

story += title('07  /  Verification', 'Test with purpose', 'Start with the smallest relevant test, then exercise the full boundary when the services are available.')
story += sub('Python tests (PowerShell, from repository root)', 'The tutor tests focus on learner flows. The graph tests need the pipeline package on PYTHONPATH; exclude live-service gate and settings checks for an offline run.')
story += [code('.venv/Scripts/python.exe -m pytest src/agent/process/tests -q\n$env:PYTHONPATH = "src/agent/gen_graph;src"\n.venv/Scripts/python.exe -m pytest src/agent/gen_graph/knowledge_graph/tests -q -k "not gate and not settings"')]
story += sub('Server and browser', 'Run node --check against changed JavaScript files. Start the server, call GET /api/database-status, and exercise the relevant workflow in the browser. A full upload and model-generated lesson need working services and may incur provider usage.')
story += sub('If storage is not ready', 'Check DATABASE_URL in the root .env, verify the selected Python environment has python-dotenv and psycopg, confirm PostgreSQL is reachable, then check Neo4j credentials and connectivity. The preflight checks both stores. Restart the server after configuration changes.')
story += sub('If course generation fails', 'Inspect the progress stage and server logs first. Verify provider credentials and model configuration, embedding dimensions, source PDF quality and the selected output mode. Resume artifacts are under .graph_jobs/.')
story += [Spacer(1, 8), callout('<b>Before you ship:</b> Verify the affected flow, note any live-service checks not run, and keep secrets and generated learner data out of commits.'), PageBreak()]

story += title('08  /  Next steps', 'Your first week', 'Build confidence by following the complete product path before changing its behavior.')
story += grid([('<b>DAY 1</b>', 'Run the app; trace a small course from upload to onboarding; record where each artifact is stored.'), ('<b>DAY 2</b>', 'Read docs/process_flow.md and the relevant stage README. Trace a roadmap action through the backend.'), ('<b>DAY 3</b>', 'Run focused tests and modify a small, well-scoped behavior. Check failure and retry paths.'), ('<b>DAY 4–5</b>', 'Explore source grounding and assessment. Inspect how IDs scope graph data and learner state, then review your change with the team.')])
story += sub('Useful API entry points', '<font name="Courier">GET /api/database-status</font> checks both databases. <font name="Courier">POST /api/process</font> starts PDF processing; <font name="Courier">GET /api/progress?id=...</font> reports job progress. <font name="Courier">POST /api/agent/roadmap</font>, <font name="Courier">/chat</font>, <font name="Courier">/graph</font> and <font name="Courier">/quiz</font> serve course interactions.')
story += sub('Keep learning', 'The presentation narrative is maintained in build_presentation.py. For detailed contracts and current behavior, prefer the implementation, stage READMEs and tests. Review .env.example whenever provider configuration changes.')
story += [Spacer(1, 16), callout('<b>Definition of ready:</b> You can run the app, explain both course modes, trace one request end to end, identify each data store, and run the tests for your change.')]

doc.build([flowable for entry in story for flowable in (entry if isinstance(entry, list) else [entry])])
print(OUTPUT)
