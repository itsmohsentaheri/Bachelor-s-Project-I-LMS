const input = document.getElementById('file-input');
const fileList = document.getElementById('file-list');
const count = document.getElementById('file-count');
const uploadBox = document.getElementById('upload-box');
const selectedFileName = document.getElementById('selected-file-name');
const chatList = document.getElementById('chat-list');
const processButton = document.getElementById('process-button');
const courseName = document.getElementById('course-name');
const outputMode = document.getElementById('output-mode');
const notice = document.getElementById('demo-note');
const courseNotifications = document.getElementById('course-notifications');
const dbStatus = document.getElementById('db-status');
const progressBox = document.getElementById('processing-progress');
const progressBar = document.getElementById('progress-bar');
const progressStage = document.getElementById('progress-stage');
const progressPercent = document.getElementById('progress-percent');
const progressElapsed = document.getElementById('progress-elapsed');
const progressMessage = document.getElementById('progress-message');
const progressLog = document.getElementById('progress-log');
const agentForm = document.getElementById('agent-form');
const helpToggle = document.getElementById('help-toggle');
const agentInput = document.getElementById('agent-input');
const agentMessages = document.getElementById('agent-messages');
const agentDocument = document.getElementById('agent-document');
const agentSend = document.getElementById('agent-send');
const filesPanel = document.getElementById('files-panel');
const learningStart = document.getElementById('learning-start');
const atomNavigator = document.getElementById('atom-navigator');
const atomStrip = document.getElementById('atom-strip');
const atomFullList = document.getElementById('atom-full-list');
let showAtomList = false;
const graphFileInput = document.getElementById('graph-file-input');
const graphImportButton = document.getElementById('graph-import-button');
const graphPanel = document.getElementById('graph-panel');
const roadmapPanel = document.getElementById('roadmap-panel');
const roadmapList = document.getElementById('roadmap-list');
const roadmapCaption = document.getElementById('roadmap-caption');
const courseView = document.getElementById('course-view');
const documentKind = document.getElementById('document-kind');
const savedState = (() => { try { return JSON.parse(localStorage.getItem('lms-workspace') || '{}'); } catch { return {}; } })();
let chats = Array.isArray(savedState.chats) ? savedState.chats : [];
let savedDocs = Array.isArray(savedState.documents) ? savedState.documents : [];
let activeChatId = savedState.activeChatId || chats[0]?.id || '';
let uploads = (Array.isArray(savedState.uploads) ? savedState.uploads : []).map(item => ({
  ...item, file: { ...item.file }, result: item.result ? { ...item.result } : null,
  missingFile: true
}));
let selected = null;
let dbReady = false;
let lastHistoryKey = '';
let activeQuiz = null;
let roadmap = null;
let selectedAtomId = null;
let selectedUnitId = null;
let atomAnswers = [];
let atomResult = null;
let courseActionError = null;
let chapterAnswers = [];
let chapterResult = null;
let onboardingError = null;
const onboardingAutoStarted = new Set();
let courseBusy = false;
let activeCourseAction = null;
const pendingChats = new Set();
const roadmapLoads = new Set();
const roadmapCache = new Map();
const graphLoads = new Set();
const graphCache = new Map();
const planBootstraps = new Set();

function cachedOutline(chat) {
  return chat?.outline?.document_id === chat.documentId ? chat.outline : null;
}

function loadingState(label) {
  const status = document.createElement('div');
  status.className = 'inline-loading';
  status.setAttribute('role', 'status');
  const spinner = document.createElement('span');
  spinner.className = 'message-spinner';
  spinner.setAttribute('aria-hidden', 'true');
  const text = document.createElement('span');
  text.textContent = label;
  status.append(spinner, text);
  return status;
}

function courseNotification(message) {
  if (!courseNotifications) return;
  const item = document.createElement('li');
  item.textContent = message;
  courseNotifications.append(item);
  while (courseNotifications.children.length > 4) courseNotifications.firstElementChild.remove();
}

async function setupCourseWindow(chat) {
  const documentId = chat?.documentId;
  if (!documentId) return;
  courseNotifications?.replaceChildren();
  graphCache.delete(documentId);
  courseNotification(`Course window is ready for ${chat.courseName || chat.title || 'your course'}.`);
  try {
    let graph = graphCache.get(documentId);
    if (!graph) {
      const response = await fetch('/api/agent/graph', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_id: documentId }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'The full graph could not be loaded.');
      graph = body.graph;
      graphCache.set(documentId, graph);
    }
    if (chat.documentId !== documentId) return;
    courseNotification(`Full graph list is ready (${graph.topics.length} topics).`);
    await preloadRoadmap(chat, true);
    const key = roadmapKey(chat);
    while (roadmapLoads.has(key)) await new Promise(resolve => setTimeout(resolve, 50));
    if (!roadmapCache.has(key)) await preloadRoadmap(chat, true);
    if (chat.documentId !== documentId) return;
    if (!roadmapCache.has(key)) throw new Error(chat.outlineError || 'The roadmap could not be loaded.');
    courseNotification(`Roadmap is ready (${roadmapCache.get(key).atoms.length} atoms).`);
    if (activeChatId === chat.id) {
      renderLearningStart(); renderCourse(); renderGraphPreview(); renderRoadmapPreview();
      notice.textContent = 'Course window, graph list, and roadmap are ready. Choose whether you know some of this material to begin.';
    }
  } catch (error) {
    if (activeChatId === chat.id && chat.documentId === documentId) {
      courseNotification(`Course setup could not finish: ${error.message}`);
    }
  }
}

function roadmapKey(chat) {
  return chat?.documentId ? `${chat.id}:${chat.documentId}` : '';
}

function scheduleOutline(chat) {
  if (!chat?.documentId) return;
  void preloadRoadmap(chat);
}

function openFileStore() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('lms-chat-files', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('files');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function storeFile(key, file) {
  const database = await openFileStore();
  try {
    await new Promise((resolve, reject) => {
      const transaction = database.transaction('files', 'readwrite');
      transaction.objectStore('files').put(file, key);
      transaction.oncomplete = resolve;
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  } finally { database.close(); }
}

async function restoreFile(key) {
  const database = await openFileStore();
  try {
    return await new Promise((resolve, reject) => {
      const request = database.transaction('files', 'readonly').objectStore('files').get(key);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } finally { database.close(); }
}

function saveChatView() {
  const chat = activeChat();
  if (!chat) return;
  chat.courseName = courseName.value;
  chat.outputMode = outputMode.value;
  chat.documentKind = documentKind.value;
  chat.draft = agentInput.value;
  chat.selectedAtomId = selectedAtomId;
  chat.selectedUnitId = selectedUnitId;
  chat.quiz = activeQuiz?.loading ? null : activeQuiz;
  chat.openPanel = !filesPanel.hidden ? 'files' : !graphPanel.hidden ? 'graph' : !roadmapPanel.hidden ? 'roadmap' : '';
  chat.helpOpen = !agentMessages.hidden;
  saveWorkspace();
}

function saveWorkspace() {
  try {
    localStorage.setItem('lms-workspace', JSON.stringify({ chats, documents: savedDocs, activeChatId,
      uploads: uploads.map(item => ({ id: item.id, chatId: item.chatId, state: item.state,
        file: { name: item.file.name, size: item.file.size, type: item.file.type, lastModified: item.file.lastModified },
        result: item.result ? { ...item.result, url: item.result.url?.startsWith('blob:') ? '' : item.result.url } : null,
        sourceUrl: item.sourceUrl, quizReport: item.quizReport })) }));
  } catch (error) { notice.textContent = `Could not save chat history: ${error.message}`; }
}

function activeChat() { return chats.find(chat => chat.id === activeChatId) || null; }

function renderChats() {
  chatList.replaceChildren();
  for (const chat of chats) {
    const button = document.createElement('button');
    button.className = `chat-item${chat.id === activeChatId ? ' active' : ''}`;
    button.type = 'button';
    button.textContent = chat.title || 'New chat';
    button.title = chat.title || 'New chat';
    button.addEventListener('click', () => activateChat(chat.id));
    chatList.append(button);
  }
}

function renderAgentMessages() {
  const chat = activeChat();
  agentMessages.replaceChildren();
  if (!chat || !chat.messages?.length) {
    const empty = document.createElement('div');
    empty.className = 'agent-empty';
    empty.textContent = chat?.documentId ? 'Ask a question about this document.' : 'Select a processed document, then send a question.';
    agentMessages.append(empty);
  } else {
    for (const [index, message] of chat.messages.entries()) {
      const bubble = document.createElement('div');
      bubble.className = `agent-message ${message.role}`;
      const content = document.createElement('div');
      content.textContent = message.content;
      bubble.append(content);
      if (message.role === 'user' && index === chat.messages.length - 1 && pendingChats.has(chat.id)) {
        const status = document.createElement('div');
        status.className = 'message-status';
        status.setAttribute('role', 'status');
        const spinner = document.createElement('span');
        spinner.className = 'message-spinner';
        spinner.setAttribute('aria-hidden', 'true');
        const label = document.createElement('span');
        label.textContent = 'Prompt sent · Waiting for a reply…';
        status.append(spinner, label);
        bubble.append(status);
      }
      agentMessages.append(bubble);
    }
    agentMessages.scrollTop = agentMessages.scrollHeight;
  }
  agentDocument.value = chat?.documentId || '';
  agentSend.disabled = !chat?.documentId || pendingChats.has(chat.id);
  renderLearningStart();
}

function renderLearningStart() {
  const chat = activeChat();
  const hasDocument = Boolean(chat?.documentId);
  const choice = chat?.initialKnowledgeChoice;
  const canRetryOpeningQuiz = choice === 'yes' && !chat?.quiz && !activeQuiz?.loading;
  learningStart.hidden = !hasDocument || (choice === 'yes' && !canRetryOpeningQuiz) || choice === 'no' || choice === 'complete';
}

function selectAtom(nodeId) {
  selectedAtomId = nodeId;
  const atom = roadmap?.atoms.find(item => item.node_id === nodeId);
  selectedUnitId = atom?.unit_id || null;
  atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
  if (activeChat()) activeChat().selectedAtomId = nodeId;
  saveWorkspace();
  renderRoadmap();
  renderCourse();
}

function socraticMessage(label, content, kind) {
  const message = document.createElement('div');
  message.className = `socratic-message ${kind}`;
  const speaker = document.createElement('div'); speaker.className = 'socratic-speaker'; speaker.textContent = label;
  const body = document.createElement('div'); body.className = 'socratic-message-body';
  appendMarkdownInline(body, content || '');
  message.append(speaker, body);
  return message;
}

function renderAtomTestHistory(parent, atom) {
  const history = Array.isArray(atom.test_history) ? atom.test_history : [];
  const attempts = history.length ? history : (atomResult?.review ? [atomResult] : []);
  attempts.forEach((attempt, attemptIndex) => {
    const section = document.createElement('section'); section.className = 'atom-test-review';
    const heading = document.createElement('h3');
    heading.textContent = `Test attempt ${attemptIndex + 1} · Score: ${attempt.score}%`;
    section.append(heading);
    (attempt.review || []).forEach((item, index) => {
      const row = document.createElement(attempt.mode === 'socratic' ? 'div' : 'p');
      if (attempt.mode === 'socratic') {
        row.className = 'socratic-history';
        row.append(
          socraticMessage(`Tutor · Question ${index + 1}`, item.question, 'tutor'),
          socraticMessage('You', item.answer, 'learner'),
          socraticMessage('Tutor · Follow-up', item.probe, 'tutor'),
          socraticMessage('You · Reflection', item.reflection, 'learner'),
          socraticMessage(`Score · ${item.score}%`, item.feedback, 'score'),
        );
        section.append(row);
        return;
      }
      const question = item.question ? `${item.question} ` : '';
      appendMarkdownInline(row, `${index + 1}. ${question}Your answer: ${item.selected} · Correct: ${item.answer}. ${item.explanation}`);
      section.append(row);
    });
    parent.append(section);
  });
  if (attempts.length && atom.status !== 'complete') {
    const hint = document.createElement('p');
    hint.textContent = 'Score at least 80% to complete this atom. Review the explanation and retest.';
    parent.append(hint);
  }
}

function appendNextAtomButton(parent, atom) {
  if (!(atom.test_history?.length || atomResult?.review) && atom.status !== 'complete') return;
  const index = roadmap?.atoms.findIndex(item => item.node_id === atom.node_id) ?? -1;
  const next = index < 0 ? null : roadmap.atoms.slice(index + 1).find(item => !item.locked);
  if (next) parent.append(courseButton(`Next atom: ${next.title}`, () => selectAtom(next.node_id), true));
}

function renderAtomNavigator() {
  const chat = activeChat();
  const atoms = roadmap?.atoms || [];
  const currentIndex = atoms.findIndex(atom => atom.node_id === selectedAtomId);
  const courseMode = roadmap?.mode || chat?.courseMode;
  const onboardingStatus = roadmap?.onboarding?.status;
  const onboardingNode = courseMode === 'knowledge_graph'
    && onboardingStatus !== 'complete' && onboardingStatus !== 'not_needed';
  const visible = Boolean((atoms.length && currentIndex >= 0) || onboardingNode);
  atomNavigator.hidden = !visible;
  atomFullList.hidden = !visible || !showAtomList;
  if (!visible) return;

  const fullListButton = document.getElementById('full-atom-list');
  fullListButton.textContent = showAtomList ? 'Back to atoms' : 'Full list';
  fullListButton.hidden = showAtomList;
  atomStrip.replaceChildren();
  atomStrip.classList.toggle('with-onboarding', onboardingNode);
  if (showAtomList) {
    atomStrip.hidden = true;
    renderAtomFullList(atoms);
    return;
  }
  atomStrip.hidden = false;
  atomFullList.replaceChildren();
  document.getElementById('atom-navigator-title').textContent = onboardingNode
    ? 'Course progress · Onboarding' : `Atom ${currentIndex + 1} of ${atoms.length}`;
  if (onboardingNode) {
    const onboarding = document.createElement('button');
    onboarding.type = 'button';
    onboarding.className = 'atom-stop onboarding-stop current';
    onboarding.textContent = 'Onboarding';
    onboarding.setAttribute('aria-current', 'step');
    onboarding.addEventListener('click', () => {
      showAtomList = false;
      renderCourse();
    });
    atomStrip.append(onboarding);
    const gap = document.createElement('span');
    gap.className = 'atom-stop-placeholder onboarding-gap';
    gap.setAttribute('aria-hidden', 'true');
    atomStrip.append(gap);
    atoms.slice(0, 6).forEach((atom, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `atom-stop${atom.status === 'complete' ? ' complete' : ''}`;
      button.textContent = `${index + 1}. ${atom.title}`;
      button.title = atom.objective || atom.title;
      button.setAttribute('aria-current', 'false');
      button.disabled = true;
      atomStrip.append(button);
    });
    return;
  }
  for (let offset = -3; offset <= 3; offset++) {
    const index = currentIndex + offset;
    if (index < 0 || index >= atoms.length) {
      const spacer = document.createElement('span'); spacer.className = 'atom-stop-placeholder';
      spacer.setAttribute('aria-hidden', 'true'); atomStrip.append(spacer); continue;
    }
    const atom = atoms[index];
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `atom-stop${index === currentIndex ? ' current' : ''}${atom.status === 'complete' ? ' complete' : ''}`;
    button.textContent = `${index + 1}. ${atom.title}`;
    button.title = atom.objective || atom.title;
    button.setAttribute('aria-current', index === currentIndex ? 'step' : 'false');
    button.disabled = courseBusy;
    button.addEventListener('click', () => selectAtom(atom.node_id));
    atomStrip.append(button);
  }
}

function renderAtomFullList(atoms) {
  atomFullList.replaceChildren();
  const heading = document.createElement('div'); heading.className = 'atom-list-heading';
  const title = document.createElement('h3'); title.textContent = 'All course atoms';
  const back = document.createElement('button'); back.type = 'button'; back.textContent = 'Back to current atom';
  back.addEventListener('click', () => { showAtomList = false; renderCourse(); });
  heading.append(title, back); atomFullList.append(heading);
  const list = document.createElement('div'); list.className = 'atom-list-cards';
  atoms.forEach((atom, index) => {
    const card = document.createElement('article'); card.className = `atom-list-card${atom.node_id === selectedAtomId ? ' selected' : ''}`;
    const name = document.createElement('h4'); name.textContent = `${index + 1}. ${atom.title}`;
    const objective = document.createElement('p'); objective.className = 'atom-list-objective';
    objective.textContent = atom.objective || 'No learning objective is available.';
    const detailsButton = document.createElement('button'); detailsButton.type = 'button';
    const isComplete = atom.status === 'complete';
    detailsButton.className = `atom-details-toggle${isComplete ? ' complete' : ''}`; detailsButton.textContent = 'Show more';
    detailsButton.setAttribute('aria-expanded', 'false');
    const metadata = document.createElement('dl'); metadata.className = 'atom-metadata';
    const listValue = (value, fallback = '—') => Array.isArray(value)
      ? (value.length ? value.map(item => item && typeof item === 'object' ? item.title || item.name || item.id || JSON.stringify(item) : item).join(', ') : fallback)
      : value == null || value === '' ? fallback : String(value);
    const misconceptionValue = Array.isArray(atom.misconceptions)
      ? atom.misconceptions.map(item => item && typeof item === 'object' ? item.description || item.title || JSON.stringify(item) : item).join('; ')
      : listValue(atom.misconceptions);
    const values = [
      ['Status', (atom.status || 'not_started').replaceAll('_', ' ')],
      ['Topic', atom.chapter || '—'],
      ['Type', atom.type || '—'],
      ['Estimated time', atom.estimated_time_min ? `${atom.estimated_time_min} min` : '—'],
      ['Difficulty', atom.difficulty_weight ?? '—'],
      ['Attempts', atom.attempts ?? 0],
      ['Score', atom.score == null ? '—' : `${atom.score}%`],
      ['Prerequisites', listValue(atom.prerequisites, 'None listed')],
      ['Leads to', listValue(atom.dependents, 'None listed')],
      ['Source chunks', listValue(atom.source_chunk_ids)],
      ['Common misconceptions', misconceptionValue],
    ];
    for (const [label, value] of values) {
      const pair = document.createElement('div');
      const term = document.createElement('dt'); term.textContent = label;
      const description = document.createElement('dd'); description.textContent = String(value);
      pair.append(term, description); metadata.append(pair);
    }
    const details = document.createElement('div'); details.className = 'atom-list-details'; details.hidden = true;
    details.append(metadata);
    detailsButton.addEventListener('click', () => {
      const expanded = details.hidden;
      details.hidden = !expanded;
      objective.classList.toggle('expanded', expanded);
      detailsButton.textContent = expanded ? 'Show less' : 'Show more';
      detailsButton.setAttribute('aria-expanded', String(expanded));
    });
    const open = document.createElement('button'); open.type = 'button';
    open.className = `open-atom${isComplete ? ' complete' : ''}`;
    open.textContent = atom.node_id === selectedAtomId ? 'Return to this atom' : 'Open this atom';
    open.disabled = courseBusy;
    open.addEventListener('click', () => { showAtomList = false; selectAtom(atom.node_id); });
    const actions = document.createElement('div'); actions.className = 'atom-list-actions';
    actions.append(detailsButton, open);
    card.append(name, objective, actions, details); list.append(card);
  });
  atomFullList.append(list);
}

document.getElementById('full-atom-list').addEventListener('click', () => {
  showAtomList = !showAtomList;
  renderCourse();
});

document.getElementById('knowledge-yes').addEventListener('click', () => {
  const chat = activeChat();
  if (!chat?.documentId) return;
  chat.initialKnowledgeChoice = 'yes';
  saveWorkspace();
  startQuiz(false);
});

document.getElementById('knowledge-no').addEventListener('click', async () => {
  const chat = activeChat();
  if (!chat?.documentId || chat.openingChoicePending) return;
  chat.openingChoicePending = true;
  chat.initialKnowledgeChoice = 'no';
  saveWorkspace();
  renderLearningStart();
  renderCourse();
  try {
    const result = await roadmapRequest('skip_opening');
    rememberRoadmap(chat, result);
    if (result.mode === 'knowledge_graph') await onboardingAction('onboarding_start');
  } catch (error) {
    notice.textContent = `Could not start the course: ${error.message}`;
    chat.initialKnowledgeChoice = null;
    chat.openingChoicePending = false;
    saveWorkspace();
    renderLearningStart();
    renderCourse();
    return;
  }
  chat.openingChoicePending = false;
  renderLearningStart();
  showAtomList = false;
  courseNotification('You chose to skip the opening quiz. The course is starting.');
  renderCourse();
  loadRoadmap();
});

function activateChat(id, initial = false) {
  if (!chats.some(chat => chat.id === id)) return;
  if (!initial) saveChatView();
  roadmap = null;
  chapterAnswers = [];
  chapterResult = null;
  onboardingError = null;
  activeChatId = id;
  showAtomList = false;
  const chat = activeChat();
  // This flag only describes an in-flight browser request. It must not survive a reload.
  if (chat.openingChoicePending) {
    delete chat.openingChoicePending;
    saveWorkspace();
  }
  chat.courseMode ||= savedDocs.find(doc => doc.id === chat.documentId)?.mode || null;
  roadmap = roadmapCache.get(roadmapKey(chat)) || null;
  if (chat.initialKnowledgeChoice === 'yes' && chat.quiz?.review && !chat.quiz.final) {
    chat.initialKnowledgeChoice = 'complete';
  }
  activeQuiz = chat.quiz || null;
  selectedAtomId = chat.selectedAtomId || null;
  selectedUnitId = chat.selectedUnitId || null;
  selected = uploads.find(item => item.chatId === id) || null;
  renderSelectedFileName();
  courseName.value = chat.courseName ?? selected?.file.name.replace(/\.pdf$/i, '') ?? '';
  outputMode.value = chat.outputMode || 'knowledge_graph';
  documentKind.value = chat.documentKind || 'textbook';
  agentInput.value = chat.draft || '';
  const panel = chat.openPanel ?? 'files';
  filesPanel.hidden = panel !== 'files';
  graphPanel.hidden = panel !== 'graph';
  roadmapPanel.hidden = panel !== 'roadmap';
  for (const name of ['files', 'graph', 'roadmap']) {
    document.getElementById(`${name}-toggle`).setAttribute('aria-expanded', String(panel === name));
  }
  agentMessages.hidden = !chat.helpOpen;
  agentForm.hidden = !chat.helpOpen;
  helpToggle.textContent = chat.helpOpen ? 'Close chat' : 'Need help? Open chat';
  helpToggle.setAttribute('aria-expanded', String(!!chat.helpOpen));
  updateProcessButton();
  processButton.disabled = !selected || selected.sourceUnavailable || selected.state === 'Processing' || !selected.file.name.toLowerCase().endsWith('.pdf');
  if (chat.progress) { resetProgressLog(); showProgress(chat.progress); }
  else progressBox.hidden = true;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  renderCourse();
  renderFiles();
  if (!graphPanel.hidden) renderGraphPreview();
  if (!roadmapPanel.hidden) renderRoadmapPreview();
  if (!graphPanel.hidden) loadGraph(true);
  scheduleOutline(chat);
}

function createChat(title, documentId = '') {
  saveChatView();
  const id = window.crypto?.randomUUID ? window.crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  chats.unshift({ id, title: title || 'New chat', documentId, messages: [], courseName: '', outputMode: 'knowledge_graph', documentKind: 'textbook' });
  activeChatId = id;
  selected = null;
  courseName.value = '';
  outputMode.value = 'knowledge_graph';
  documentKind.value = 'textbook';
  agentInput.value = '';
  activeQuiz = null;
  selectedAtomId = null;
  roadmap = null;
  progressBox.hidden = true;
  filesPanel.hidden = false;
  graphPanel.hidden = true;
  roadmapPanel.hidden = true;
  agentMessages.hidden = true;
  agentForm.hidden = true;
  helpToggle.textContent = 'Need help? Open chat';
  helpToggle.setAttribute('aria-expanded', 'false');
  for (const name of ['files', 'graph', 'roadmap']) {
    document.getElementById(`${name}-toggle`).setAttribute('aria-expanded', String(name === 'files'));
  }
  renderSelectedFileName();
  updateProcessButton();
  processButton.disabled = true;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  renderCourse();
  renderFiles();
  return chats[0];
}

function renderSelectedFileName() {
  selectedFileName.textContent = selected?.file?.name || '';
  selectedFileName.hidden = !selected?.file?.name;
}

function renderDocumentOptions() {
  const current = activeChat()?.documentId || '';
  agentDocument.replaceChildren(new Option('Choose a document', ''));
  for (const doc of savedDocs) agentDocument.add(new Option(doc.name, doc.id));
  agentDocument.value = current;
  agentSend.disabled = !current || pendingChats.has(activeChat()?.id);
}

agentForm.hidden = true;
renderChats();
renderDocumentOptions();
renderAgentMessages();
for (const item of uploads) {
  if (item.state !== 'Processing') continue;
  item.state = 'Interrupted — process again';
  const chat = chats.find(entry => entry.id === item.chatId);
  if (chat) chat.progress = { stage: 'Interrupted', percent: 0, message: 'Processing was interrupted. Process the saved file again.' };
}
if (activeChatId) activateChat(activeChatId, true);
helpToggle.addEventListener('click', () => {
  const open = agentMessages.hidden;
  agentMessages.hidden = !open;
  agentForm.hidden = !open;
  helpToggle.textContent = open ? 'Close chat' : 'Need help? Open chat';
  helpToggle.setAttribute('aria-expanded', String(open));
  saveChatView();
});

function modeLabel() {
  return outputMode.value === 'linear' ? 'reading path' : 'knowledge graph';
}

function updateProcessButton() {
  processButton.textContent = outputMode.value === 'linear' ? 'Build reading path' : 'Build knowledge graph';
}
outputMode.addEventListener('change', () => { updateProcessButton(); saveChatView(); });
documentKind.addEventListener('change', saveChatView);
courseName.addEventListener('input', saveChatView);
agentInput.addEventListener('input', saveChatView);
updateProcessButton();

function renderHistory(history, currentMessage) {
  // Calls without a server history (e.g. the final CSV response) keep the log.
  if (!Array.isArray(history)) return;
  const entries = history.slice();
  // The newest entry is already shown as the live message above the log.
  if (entries.length && entries[entries.length - 1].message === currentMessage) entries.pop();
  const recent = entries.slice(-6);
  const key = recent.map(entry => `${entry.stage}|${entry.message}`).join('\n');
  if (key === lastHistoryKey) return;
  lastHistoryKey = key;
  progressLog.replaceChildren(...recent.map(entry => {
    const row = document.createElement('li');
    if (entry.stage) {
      const stage = document.createElement('span');
      stage.className = 'log-stage';
      stage.textContent = entry.stage;
      row.append(stage);
    }
    const text = document.createElement('span');
    text.textContent = entry.message;
    row.append(text);
    return row;
  }));
  progressLog.scrollTop = progressLog.scrollHeight;
}

function resetProgressLog() {
  lastHistoryKey = '';
  progressLog.replaceChildren();
}

function showProgress({ stage, percent, message, elapsedSeconds, history }) {
  progressBox.hidden = false;
  progressStage.textContent = stage || 'Processing';
  progressBar.value = Math.max(0, Math.min(100, Number(percent) || 0));
  progressPercent.textContent = `${Math.round(progressBar.value)}%`;
  const elapsed = Math.max(0, Number(elapsedSeconds) || 0);
  progressElapsed.textContent = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`;
  progressMessage.textContent = message || '';
  renderHistory(history, message);
}

async function watchProgress(jobId, isActive, chatId) {
  while (isActive()) {
    try {
      const response = await fetch(`/api/progress?id=${encodeURIComponent(jobId)}`, { cache: 'no-store' });
      if (response.ok) {
        const state = await response.json();
        const chat = chats.find(entry => entry.id === chatId);
        if (chat) { chat.progress = state; saveWorkspace(); }
        if (activeChatId === chatId) {
          showProgress(state);
          if (state.resumed) notice.textContent = 'This file matches a previous upload. Resuming from its saved progress.';
        }
        if (state.status === 'complete' || state.status === 'failed') return;
      }
    } catch { /* the upload request will report a server disconnect */ }
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
}

// The backend stores uploaded PDF chunks in PostgreSQL and saves the generated
// knowledge graph in Neo4j; show both storage states up front
// so a missing DATABASE_URL or NEO4J_URI is caught before an upload.
async function refreshDbStatus() {
  dbReady = false;
  dbStatus.className = 'db-status checking';
  dbStatus.innerHTML = '<i></i> Checking storage…';
  try {
    const response = await fetch('/api/database-status');
    const body = await response.json().catch(() => ({}));
    if (response.ok && body.ok) {
      dbReady = true;
      dbStatus.className = 'db-status ok';
      dbStatus.innerHTML = '<i></i> PostgreSQL + Neo4j connected';
    } else {
      dbStatus.className = 'db-status bad';
      dbStatus.innerHTML = `<i></i> Storage not ready: ${body.error || 'unknown error'}`;
    }
  } catch {
    dbStatus.className = 'db-status bad';
    dbStatus.innerHTML = '<i></i> Storage not ready: the server did not answer the status check.';
  }
}
refreshDbStatus();

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function addFiles(files) {
  for (const file of files) {
    if (!file.name.toLowerCase().endsWith('.pdf') || file.size > 20 * 1024 * 1024) {
      notice.textContent = 'Choose a PDF file smaller than 20 MB.';
      continue;
    }
    const chat = createChat(file.name, '');
    chat.courseName = file.name.replace(/\.pdf$/i, '');
    const item = { id: chat.id, file, result: null, state: 'Ready to process', chatId: chat.id };
    uploads.unshift(item);
    selected = item;
    storeFile(`${item.id}:source`, file).catch(error => { notice.textContent = `Could not save ${file.name}: ${error.message}`; });
    item.uploadPromise = fetch(`/api/file?id=${encodeURIComponent(item.id)}&kind=source`, { method: 'POST', headers: {
      'Content-Type': 'application/pdf', 'X-File-Name': encodeURIComponent(file.name)
    }, body: file }).then(async response => {
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'Could not save the uploaded PDF.');
      item.sourceUrl = body.url;
      saveWorkspace();
      if (activeChatId === item.chatId) renderFiles();
    }).catch(error => { notice.textContent = `Could not retain ${file.name} on the server: ${error.message}`; });
  }
  if (selected) courseName.value = selected.file.name.replace(/\.pdf$/i, '');
  saveChatView();
  renderSelectedFileName();
  processButton.disabled = !selected;
  notice.textContent = selected ? `PDF selected. Build its ${modeLabel()} when ready.` : notice.textContent;
  renderChats();
  renderFiles();
}

function renderFiles() {
  const chat = activeChat();
  const chatUploads = uploads.filter(item => item.chatId === chat?.id);
  const archivedDocs = savedDocs.filter(doc => doc.id === chat?.documentId && !chatUploads.some(item => item.result?.documentId === doc.id));
  const totalFiles = chatUploads.length + archivedDocs.length + chatUploads.filter(item => item.quizReport).length + (chat?.finalQuizReport ? 1 : 0);
  count.textContent = `${totalFiles} ${totalFiles === 1 ? 'file' : 'files'}`;
  fileList.replaceChildren();
  if (!chatUploads.length && !archivedDocs.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.textContent = 'Files you upload will appear here.';
    fileList.append(empty);
    return;
  }
  for (const item of chatUploads) {
    const row = document.createElement('div');
    row.className = 'file-row';
    const icon = document.createElement('span');
    icon.className = 'file-icon';
    icon.textContent = item.result ? 'CSV' : 'PDF';
    const info = document.createElement('div');
    info.className = 'file-info';
    const name = document.createElement('div');
    name.className = 'file-name';
    name.textContent = item.result?.name || item.file.name;
    const meta = document.createElement('div');
    meta.className = 'file-meta';
    meta.textContent = `${formatSize(item.result?.size ?? item.file.size)} · ${item.result ? (item.result.mode === 'linear' ? 'Reading path CSV' : 'Graph stored in Neo4j + CSV') : 'Source PDF'}`;
    info.append(name, meta);
    const state = document.createElement('span');
    state.className = 'file-state';
    state.textContent = item.resultUnavailable ? 'Result file unavailable'
      : item.sourceUnavailable && !item.result ? 'Source file unavailable' : item.state;
    row.append(icon, info, state);
    if (item.sourceUrl || item.id) {
      const sourceLink = document.createElement('a');
      sourceLink.className = 'download'; sourceLink.href = item.sourceUrl || '#';
      sourceLink.download = item.file.name; sourceLink.textContent = 'Download original';
      if (!item.sourceUrl) sourceLink.addEventListener('click', async event => {
        event.preventDefault();
        try {
          const source = await restoreFile(`${item.id}:source`);
          if (!source) throw new Error('The saved original is missing from this browser.');
          const temporary = URL.createObjectURL(source);
          const link = document.createElement('a'); link.href = temporary; link.download = item.file.name;
          link.click(); setTimeout(() => URL.revokeObjectURL(temporary), 60000);
        } catch (error) { notice.textContent = error.message; }
      });
      row.append(sourceLink);
    }
    if (item.result) {
      const link = document.createElement('a');
      link.className = 'download';
      link.href = item.result.url || '#';
      link.download = item.result.name;
      link.textContent = 'Download';
      if (!item.result.url) {
        const downloadSavedResult = async event => {
          event.preventDefault();
          try {
            const result = item.id && await restoreFile(`${item.id}:result`);
            if (!result) throw new Error('The saved CSV is missing. Process the source file again.');
            item.result.url = URL.createObjectURL(result);
            link.href = item.result.url;
            link.removeEventListener('click', downloadSavedResult);
            link.click();
          } catch (error) {
            item.resultUnavailable = true;
            notice.textContent = error.message;
            renderFiles();
          }
        };
        link.addEventListener('click', downloadSavedResult);
      }
      row.append(link);
    }
    fileList.append(row);
    if (item.quizReport) {
      const reportRow = document.createElement('div'); reportRow.className = 'file-row';
      const reportIcon = document.createElement('span'); reportIcon.className = 'file-icon'; reportIcon.textContent = 'MD';
      const reportInfo = document.createElement('div'); reportInfo.className = 'file-info';
      const reportName = document.createElement('div'); reportName.className = 'file-name'; reportName.textContent = 'quiz.md';
      const reportMeta = document.createElement('div'); reportMeta.className = 'file-meta'; reportMeta.textContent = 'Learner assessment · quiz report';
      reportInfo.append(reportName, reportMeta);
      const reportLink = document.createElement('a'); reportLink.className = 'download'; reportLink.href = item.quizReport; reportLink.download = 'quiz.md'; reportLink.textContent = 'Download';
      reportRow.append(reportIcon, reportInfo, reportLink); fileList.append(reportRow);
    }
  }
  for (const doc of archivedDocs) {
    const row = document.createElement('div');
    row.className = 'file-row';
    const icon = document.createElement('span');
    icon.className = 'file-icon';
    icon.textContent = doc.quizReport ? 'MD' : doc.graphDownloadUrl ? 'CSV' : 'PDF';
    const info = document.createElement('div');
    info.className = 'file-info';
    const name = document.createElement('div');
    name.className = 'file-name';
    name.textContent = doc.quizReport ? 'quiz.md' : doc.name;
    const meta = document.createElement('div');
    meta.className = 'file-meta';
    meta.textContent = doc.quizReport ? 'Learner assessment · quiz report' : doc.graphDownloadUrl ? 'Imported graph · available to agent' : 'Saved document · available to agent';
    info.append(name, meta);
    row.append(icon, info);
    if (doc.sourceUrl) {
      const sourceLink = document.createElement('a'); sourceLink.className = 'download';
      sourceLink.href = doc.sourceUrl; sourceLink.download = doc.name;
      sourceLink.textContent = 'Download original'; row.append(sourceLink);
    }
    if (doc.quizReport) {
      const link = document.createElement('a'); link.className = 'download'; link.href = doc.quizReport; link.download = 'quiz.md'; link.textContent = 'Download'; row.append(link);
    } else if (doc.graphDownloadUrl) {
      const link = document.createElement('a'); link.className = 'download'; link.href = doc.graphDownloadUrl; link.download = 'imported-graph.csv'; link.textContent = 'Download'; row.append(link);
    }
    fileList.append(row);
  }
  const finalUrl = activeChat()?.finalQuizReport;
  if (finalUrl) {
    const row = document.createElement('div'); row.className = 'file-row';
    const icon = document.createElement('span'); icon.className = 'file-icon'; icon.textContent = 'MD';
    const info = document.createElement('div'); info.className = 'file-info';
    const name = document.createElement('div'); name.className = 'file-name'; name.textContent = 'final-quiz.md';
    const meta = document.createElement('div'); meta.className = 'file-meta'; meta.textContent = 'Final course assessment';
    info.append(name, meta);
    const link = document.createElement('a'); link.className = 'download'; link.href = finalUrl; link.download = 'final-quiz.md'; link.textContent = 'Download';
    row.append(icon, info, link); fileList.append(row);
  }
}

function renderGraphPreview() {
  const chat = activeChat();
  const outline = cachedOutline(chat);
  const content = document.getElementById('graph-content');
  const caption = document.getElementById('graph-caption');
  content.replaceChildren();
  if (!chat?.documentId || !outline) {
    caption.textContent = chat?.documentId ? 'Preparing topic names…' : 'Select a processed document to inspect its topics.';
    if (chat?.outlineError) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = chat.outlineError;
      content.append(empty);
    } else if (chat?.documentId) content.append(loadingState('Loading graph topics…'));
    else {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = 'Choose a processed document first.';
      content.append(empty);
    }
    if (chat?.outlineError) content.append(courseButton('Retry', () => preloadRoadmap(chat, true)));
    return;
  }
  caption.textContent = `${outline.course || 'Course'} · ${outline.topics.length} topics · Select a topic for full details`;
  const list = document.createElement('div');
  list.className = 'graph-topic-list';
  for (const topic of outline.topics) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'graph-topic graph-preview-topic';
    button.textContent = topic.title;
    button.addEventListener('click', () => loadGraph(true, topic.node_id));
    list.append(button);
  }
  content.append(list);
}

function renderRoadmapPreview() {
  const chat = activeChat();
  const outline = cachedOutline(chat);
  roadmapList.replaceChildren();
  if (!chat?.documentId || !outline) {
    roadmapCaption.textContent = chat?.outlineError || (chat?.documentId ? 'Loading topic names in the background…' : 'Choose a processed document to see its atoms.');
    if (chat?.outlineError) roadmapList.append(courseButton('Retry', () => preloadRoadmap(chat, true)));
    else if (chat?.documentId) roadmapList.append(loadingState('Loading atom names…'));
    return;
  }
  roadmapCaption.textContent = `${outline.topics.length} topics · Select a topic to load lessons and progress`;
  roadmapList.append(courseButton('Open full course', () => loadRoadmap()));
  const topics = new Map(outline.topics.map(topic => [topic.node_id, topic]));
  for (const chapter of outline.chapters) {
    const heading = document.createElement('div');
    heading.className = 'roadmap-chapter'; heading.textContent = chapter.title;
    roadmapList.append(heading);
    for (const atomId of chapter.atom_ids) {
      const topic = topics.get(atomId);
      if (!topic) continue;
      const button = courseButton(topic.title, async () => {
        selectedAtomId = atomId;
        await loadRoadmap();
        if (activeChatId === chat.id && roadmap) {
          roadmapPanel.hidden = true;
          document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
          saveChatView();
        }
      });
      button.className = 'roadmap-atom';
      roadmapList.append(button);
    }
  }
}

async function quizRequest(action, extra = {}) {
  const chat = activeChat();
  const response = await fetch('/api/agent/quiz', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, chat_id: chat.id, document_id: chat.documentId, ...extra }) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'The quiz request failed.');
  return body;
}

async function roadmapRequest(action, extra = {}, chat = activeChat()) {
  const response = await fetch('/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, chat_id: chat.id, document_id: chat.documentId, ...extra }) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'The roadmap request failed.');
  return body;
}

function rememberRoadmap(chat, result) {
  if (!chat?.documentId || !result) return;
  roadmapCache.set(roadmapKey(chat), result);
  if (activeChatId === chat.id && activeChat()?.documentId === chat.documentId) roadmap = result;
}

async function preloadRoadmap(chat, force = false) {
  const documentId = chat?.documentId;
  const key = roadmapKey(chat);
  if (!key || (!force && roadmapCache.has(key)) || roadmapLoads.has(key)) return;
  roadmapCache.delete(key);
  roadmapLoads.add(key);
  if (activeChatId === chat.id && !activeQuiz) {
    courseView.replaceChildren(loadingState('Preparing the atom list…'));
    courseView.hidden = false;
  }
  try {
    const result = await roadmapRequest('roadmap', {}, chat);
    if (chat.documentId !== documentId || result.document_id !== documentId) return;
    rememberRoadmap(chat, result);
    chat.outline = {
      document_id: documentId,
      course: result.course,
      mode: result.mode,
      topics: result.atoms.map(atom => ({
        node_id: atom.node_id,
        title: atom.title,
        topic: atom.chapter || 'Course',
      })),
      chapters: (result.chapters || []).map(chapter => ({
        title: chapter.title,
        atom_ids: chapter.atom_ids || [],
      })),
    };
    chat.outlineError = '';
    chat.courseMode = result.mode;
    const selectedId = chat.selectedAtomId;
    if (!selectedId || !result.atoms.some(atom => atom.node_id === selectedId)) {
      chat.selectedAtomId = result.atoms.find(atom => atom.status !== 'complete' && !atom.locked)?.node_id
        || result.atoms.find(atom => !atom.locked)?.node_id || result.atoms[0]?.node_id || null;
    }
    saveWorkspace();
    if (activeChatId === chat.id) {
      selectedAtomId = chat.selectedAtomId;
      selectedUnitId = result.atoms.find(atom => atom.node_id === selectedAtomId)?.unit_id || null;
      renderRoadmap();
      renderCourse();
      if (!graphPanel.hidden) loadGraph(false);
      if (!roadmapPanel.hidden) renderRoadmapPreview();
    }
  } catch (error) {
    if (chat.documentId === documentId) chat.outlineError = error.message;
    if (activeChatId === chat.id && chat.documentId === documentId && !activeQuiz) {
      courseView.replaceChildren();
      const message = document.createElement('span');
      message.textContent = `The atom list could not be preloaded: ${error.message}`;
      const status = loadingState('');
      status.classList.add('inline-loading-error');
      status.replaceChildren(message, courseButton('Retry loading atoms', () => preloadRoadmap(chat, true)));
      courseView.append(status);
      if (!graphPanel.hidden) renderGraphPreview();
      if (!roadmapPanel.hidden) renderRoadmapPreview();
    }
  } finally {
    roadmapLoads.delete(key);
  }
}

function courseButton(label, action, primary = false) {
  const button = document.createElement('button');
  button.type = 'button'; button.textContent = label;
  if (primary) button.className = 'primary';
  button.disabled = courseBusy;
  button.addEventListener('click', action);
  return button;
}

async function loadRoadmap() {
  const chat = activeChat();
  if (!chat?.documentId) { roadmap = null; renderRoadmap(); renderCourse(); return; }
  const chatId = chat.id, documentId = chat.documentId;
  const key = roadmapKey(chat);
  if (roadmapCache.has(key)) {
    roadmap = roadmapCache.get(key);
    chat.courseMode = roadmap.mode;
    selectedAtomId = chat.selectedAtomId && roadmap.atoms.some(atom => atom.node_id === chat.selectedAtomId)
      ? chat.selectedAtomId : roadmap.atoms[0]?.node_id || null;
    selectedUnitId = roadmap.atoms.find(atom => atom.node_id === selectedAtomId)?.unit_id || null;
    renderRoadmap(); renderCourse();
    return;
  }
  if (roadmapLoads.has(key)) return;
  roadmapLoads.add(key);
  roadmapCaption.textContent = 'Loading full course…';
  courseView.replaceChildren(loadingState('Loading your course atoms…'));
  courseView.hidden = false;
  try {
    const result = await roadmapRequest('roadmap');
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    rememberRoadmap(chat, result);
    chat.courseMode = result.mode;
    saveWorkspace();
    if (!selectedAtomId || !roadmap.atoms.some(atom => atom.node_id === selectedAtomId)) {
      selectedAtomId = roadmap.atoms.find(atom => atom.status !== 'complete' && !atom.locked)?.node_id
        || roadmap.atoms.find(atom => !atom.locked)?.node_id
        || roadmap.atoms[0]?.node_id || null;
    }
    const selectedAtom = roadmap.atoms.find(atom => atom.node_id === selectedAtomId);
    selectedUnitId = selectedAtom?.unit_id || null;
    renderRoadmap(); renderCourse();
  } catch (error) {
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    if (cachedOutline(chat)) {
      renderRoadmapPreview();
      roadmapCaption.textContent = error.message;
      return;
    }
    roadmapCaption.textContent = error.message;
    roadmapList.replaceChildren();
    if (activeQuiz) return;
    courseView.textContent = error.message;
    courseView.hidden = false;
  } finally {
    roadmapLoads.delete(key);
  }
}

function renderRoadmap() {
  if (activeChat() && activeChat().selectedAtomId !== selectedAtomId) {
    activeChat().selectedAtomId = selectedAtomId;
    saveWorkspace();
  }
  roadmapList.replaceChildren();
  if (!roadmap) { roadmapCaption.textContent = 'Choose a processed document to see its atoms.'; return; }
  if (roadmap.mode === 'knowledge_graph' && !['no', 'complete'].includes(activeChat()?.initialKnowledgeChoice)) {
    roadmapCaption.textContent = 'Answer the starting question in the course to open its atoms.';
    return;
  }
  const done = roadmap.atoms.filter(atom => atom.status === 'complete').length;
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = roadmap.mode === 'linear' || onboardingState.status === 'complete';
  if (!chaptersMode) {
    roadmapCaption.textContent = 'Tell the agent about your goals to build a personalized roadmap.';
    return;
  }
  if (roadmap.chapters?.length) {
    const current = roadmap.chapters.find(chapter => chapter.unlocked && !chapter.quiz_complete);
    const skipped = Array.isArray(onboardingState.skipped) ? onboardingState.skipped : [];
    const skippedNote = skipped.length ? ` · ${skipped.length} skipped for your goals` : '';
    roadmapCaption.textContent = current
      ? `Chapter ${current.index + 1} of ${roadmap.chapters.length} · ${done}/${roadmap.atoms.length} atoms complete${skippedNote}`
      : `All chapters complete · ${done}/${roadmap.atoms.length} atoms${skippedNote}`;
    for (const chapter of roadmap.chapters) {
      const heading = document.createElement('div');
      heading.className = `roadmap-chapter${chapter.complete ? ' complete' : ''}${chapter.unlocked ? '' : ' locked'}`;
      const suffix = chapter.quiz_complete ? ' ✓'
        : chapter.complete ? ' · chapter quiz due'
          : chapter.unlocked ? '' : ' · locked';
      heading.textContent = `Chapter ${chapter.index + 1} · ${chapter.title}${suffix}`;
      roadmapList.append(heading);
      if (roadmap.adaptive?.enabled && Array.isArray(chapter.units)) {
        for (const unit of chapter.units) {
          const block = document.createElement('div'); block.className = 'roadmap-unit';
          const head = document.createElement('button'); head.type = 'button';
          head.className = `roadmap-unit-head${unit.status === 'complete' ? ' complete' : ''}`;
          head.textContent = `Unit ${unit.order} · ${unit.title}`;
          head.disabled = courseBusy || !chapter.unlocked;
          head.addEventListener('click', () => {
            const first = unit.atom_ids.map(id => roadmap.atoms.find(item => item.node_id === id))
              .find(item => item && item.status !== 'complete')
              || roadmap.atoms.find(item => item.node_id === unit.atom_ids[0]);
            selectedUnitId = unit.unit_id; selectedAtomId = first?.node_id || null;
            atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
            renderRoadmap(); renderCourse();
            roadmapPanel.hidden = true; document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
          });
          const meta = document.createElement('div'); meta.className = 'unit-meta';
          meta.textContent = `${depthLabel(unit.teaching_depth)} · ${unit.estimated_minutes} min · ${unit.atom_ids.length} concept${unit.atom_ids.length === 1 ? '' : 's'}${unit.status === 'complete' ? ' · complete' : ''}`;
          if (chapter.plan?.stale) { const dot = document.createElement('span'); dot.className = 'lesson-warning'; dot.textContent = ' · plan may be stale'; meta.append(dot); }
          block.append(head, meta);
          const rows = document.createElement('div'); rows.className = 'unit-atoms';
          for (const atomId of unit.atom_ids) {
            const atom = roadmap.atoms.find(item => item.node_id === atomId);
            if (!atom) continue;
            const row = courseButton(atom.title, () => {
              selectedAtomId = atom.node_id; selectedUnitId = unit.unit_id;
              atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
              renderRoadmap(); renderCourse();
              roadmapPanel.hidden = true; document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
            });
            row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}${atom.locked ? ' locked' : ''}`;
            row.setAttribute('aria-label', `${atom.title}, ${atom.status.replace('_', ' ')}`);
            row.disabled = courseBusy || atom.locked;
            rows.append(row);
          }
          block.append(rows);
          roadmapList.append(block);
        }
        continue;
      }
      for (const atomId of chapter.atom_ids) {
        const atom = roadmap.atoms.find(item => item.node_id === atomId);
        if (!atom) continue;
        const row = courseButton(atom.title, () => {
          selectedAtomId = atom.node_id; atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
          renderRoadmap(); renderCourse();
          roadmapPanel.hidden = true; document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
        });
        row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}${atom.locked ? ' locked' : ''}`;
        row.setAttribute('aria-label', `${atom.title}, ${atom.status.replace('_', ' ')}`);
        row.disabled = courseBusy || atom.locked;
        roadmapList.append(row);
      }
    }
    return;
  }
  roadmapCaption.textContent = `${done}/${roadmap.atoms.length} atoms complete`;
  roadmap.atoms.forEach((atom, index) => {
    const row = courseButton(`${index + 1}. ${atom.title}`, () => {
      selectedAtomId = atom.node_id; atomResult = null; atomAnswers = []; renderRoadmap(); renderCourse();
      roadmapPanel.hidden = true; document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
    });
    row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}`;
    row.setAttribute('aria-label', `${atom.title}, ${atom.status.replace('_', ' ')}`);
    roadmapList.append(row);
  });
}

function appendCourseActionError(parent, actions) {
  const failure = courseActionError;
  if (!failure || failure.nodeId !== selectedAtomId || !actions.includes(failure.action)) return;
  const message = document.createElement('p');
  message.className = 'course-error course-action-error';
  message.setAttribute('role', 'alert');
  message.textContent = failure.message;
  parent.append(message);
}

async function courseAction(action, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId, nodeId = selectedAtomId;
  courseActionError = null;
  courseBusy = true; activeCourseAction = action; renderCourse();
  try {
    const result = await roadmapRequest(action, { node_id: nodeId, ...extra });
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    rememberRoadmap(activeChat(), result); atomResult = result.result || null; atomAnswers = [];
    renderRoadmap();
  } catch (error) { courseActionError = { action, nodeId, message: error.message }; }
  finally { courseBusy = false; activeCourseAction = null; renderCourse(); }
}

async function chapterAction(action, chapter, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId;
  courseBusy = true; renderCourse();
  try {
    const result = await roadmapRequest(action, { chapter, ...extra });
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    rememberRoadmap(activeChat(), result); chapterResult = result.result || null; chapterAnswers = [];
    renderRoadmap();
  } catch (error) { chapterResult = { error: error.message }; }
  finally { courseBusy = false; renderCourse(); }
}

async function onboardingAction(action, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId;
  courseBusy = true; onboardingError = null; renderCourse();
  try {
    const result = await roadmapRequest(action, extra);
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    const chat = activeChat();
    rememberRoadmap(chat, result);
    if (result.onboarding?.status === 'complete' && cachedOutline(chat)) {
      chat.outline.chapters = result.chapters.map(chapter => ({ title: chapter.title, atom_ids: chapter.atom_ids }));
      saveWorkspace();
    }
    renderRoadmap();
  } catch (error) { onboardingError = error.message; }
  finally { courseBusy = false; renderCourse(); }
}

function renderOnboarding() {
  const onboardingState = roadmap.onboarding || {};
  const card = document.createElement('div'); card.className = 'course-card onboarding-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = 'Onboarding · shape your course';
  const intro = document.createElement('p');
  intro.textContent = 'A few questions so the agent can build a roadmap around your goals.';
  card.append(heading, intro);
  const log = document.createElement('div'); log.className = 'onboarding-messages';
  const messages = onboardingState.messages || [];
  if (!messages.length) {
    const empty = document.createElement('p');
    empty.textContent = courseBusy ? 'Preparing the first question…' : 'Starting onboarding…';
    log.append(empty);
  }
  for (const message of messages) {
    const bubble = document.createElement('div');
    bubble.className = `agent-message ${message.role}`;
    bubble.textContent = message.content;
    log.append(bubble);
  }
  card.append(log);
  if (onboardingError) {
    const error = document.createElement('p'); error.className = 'course-error';
    error.textContent = onboardingError; card.append(error);
    if (onboardingState.status === 'not_started') {
      card.append(courseButton('Retry onboarding', () => onboardingAction('onboarding_start'), true));
    }
  }
  if (onboardingState.status !== 'complete') {
    const form = document.createElement('div'); form.className = 'onboarding-form';
    const input = document.createElement('textarea');
    input.rows = 2; input.maxLength = 2000; input.placeholder = 'Type your answer…'; input.disabled = courseBusy;
    const send = courseButton('Send answer', () => {
      const text = input.value.trim();
      if (text) onboardingAction('onboarding_reply', { message: text });
    }, true);
    send.disabled = courseBusy;
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); send.click(); }
    });
    form.append(input, send); card.append(form);
  }
  courseView.append(card);
}

function depthLabel(depth) {
  return depth === 'brief' ? 'Brief' : depth === 'deep' ? 'Deep' : 'Standard';
}

function appendLines(parent, title, lines) {
  if (!Array.isArray(lines) || !lines.length) return;
  const heading = document.createElement('h4'); heading.textContent = title; parent.append(heading);
  const list = document.createElement('ul');
  for (const line of lines) { const item = document.createElement('li'); item.textContent = line; list.append(item); }
  parent.append(list);
}

function mathElement(name, content = '') {
  const element = document.createElementNS('http://www.w3.org/1998/Math/MathML', name);
  if (content) element.textContent = content;
  return element;
}

function appendMathExpression(parent, expression, display) {
  const source = String(expression || '');
  const symbols = {
    alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ',
    lambda: 'λ', mu: 'μ', pi: 'π', rho: 'ρ', sigma: 'σ', phi: 'φ', omega: 'ω',
    Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Omega: 'Ω',
    times: '×', cdot: '·', div: '÷', pm: '±', le: '≤', leq: '≤', ge: '≥', geq: '≥',
    neq: '≠', approx: '≈', in: '∈', notin: '∉', to: '→', rightarrow: '→', leftarrow: '←',
    infinity: '∞', partial: '∂', infty: '∞', degree: '°', percent: '%',
    sum: '∑', prod: '∏', int: '∫', ldots: '…', cdots: '⋯', dots: '…',
  };
  const greekCommands = new Set([
    'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'theta', 'lambda', 'mu', 'pi',
    'rho', 'sigma', 'phi', 'omega', 'Gamma', 'Delta', 'Theta', 'Lambda', 'Pi',
    'Sigma', 'Phi', 'Omega',
  ]);
  let position = 0;
  const skipSpace = () => { while (/\s/.test(source[position] || '') && position < source.length) position += 1; };
  const readRawGroup = () => {
    skipSpace();
    if (source[position] !== '{') return source[position++] || '';
    position += 1;
    const start = position;
    let depth = 1;
    while (position < source.length && depth) {
      if (source[position] === '{') depth += 1;
      else if (source[position] === '}') depth -= 1;
      position += 1;
    }
    return source.slice(start, Math.max(start, position - 1));
  };
  const parseGroup = () => {
    skipSpace();
    if (source[position] !== '{') return parseAtom();
    position += 1;
    const group = parseSequence(true);
    if (source[position] === '}') position += 1;
    return group;
  };
  const parseAtom = () => {
    skipSpace();
    if (position >= source.length) return mathElement('mrow');
    const character = source[position++];
    if (character === '{') {
      const group = parseSequence(true);
      if (source[position] === '}') position += 1;
      return group;
    }
    if (character === '\\') {
      const command = source.slice(position).match(/^[A-Za-z]+/)?.[0];
      if (!command) {
        const escaped = source[position++] || '\\';
        return mathElement('+-=*/(),.[]'.includes(escaped) ? 'mo' : 'mi', escaped);
      }
      position += command.length;
      if (command === 'frac' || command === 'dfrac' || command === 'tfrac') {
        const fraction = mathElement('mfrac'); fraction.append(parseGroup(), parseGroup()); return fraction;
      }
      if (command === 'sqrt') {
        skipSpace();
        if (source[position] === '[') {
          position += 1; const indexStart = position;
          while (position < source.length && source[position] !== ']') position += 1;
          const index = source.slice(indexStart, position); if (source[position] === ']') position += 1;
          const root = mathElement('mroot'); root.append(parseGroup(), parseMathText(index)); return root;
        }
        const root = mathElement('msqrt'); root.append(parseGroup()); return root;
      }
      if (command === 'text' || command === 'mbox' || command === 'operatorname') {
        return mathElement('mtext', readRawGroup());
      }
      if (command === 'mathrm' || command === 'mathbf' || command === 'mathit') {
        const node = parseGroup();
        node.setAttribute('mathvariant', command === 'mathrm' ? 'normal' : command === 'mathbf' ? 'bold' : 'italic');
        return node;
      }
      if (command === 'left' || command === 'right' || command === 'displaystyle' || command === 'textstyle') return parseAtom();
      if (command === ',') { const space = mathElement('mspace'); space.setAttribute('width', '.167em'); return space; }
      if (command === ';') { const space = mathElement('mspace'); space.setAttribute('width', '.278em'); return space; }
      if (command === '!') { const space = mathElement('mspace'); space.setAttribute('width', '-.167em'); return space; }
      if (symbols[command]) return mathElement(greekCommands.has(command) ? 'mi' : 'mo', symbols[command]);
      if (/^(sin|cos|tan|log|ln|lim|max|min)$/.test(command)) return mathElement('mi', command);
      return mathElement('mi', `\\${command}`);
    }
    if (/\d/.test(character)) {
      const rest = source.slice(position).match(/^\d*(?:\.\d+)?/)?.[0] || '';
      position += rest.length; return mathElement('mn', character + rest);
    }
    if (/[A-Za-z]/.test(character)) return mathElement('mi', character);
    if (character === ' ') return mathElement('mspace');
    return mathElement('mo', character);
  };
  const parseSequence = (stopAtBrace = false) => {
    const row = mathElement('mrow');
    while (position < source.length) {
      skipSpace();
      if (position >= source.length || (stopAtBrace && source[position] === '}')) break;
      let base = parseAtom();
      let subscript = null, superscript = null;
      while (position < source.length && (source[position] === '_' || source[position] === '^')) {
        const marker = source[position++];
        const script = parseGroup();
        if (marker === '_') subscript = script; else superscript = script;
      }
      if (subscript && superscript) {
        const scripted = mathElement('msubsup'); scripted.append(base, subscript, superscript); base = scripted;
      } else if (subscript) {
        const scripted = mathElement('msub'); scripted.append(base, subscript); base = scripted;
      } else if (superscript) {
        const scripted = mathElement('msup'); scripted.append(base, superscript); base = scripted;
      }
      row.append(base);
    }
    return row.childNodes.length === 1 ? row.firstChild : row;
  };
  const parseMathText = (value) => {
    const group = mathElement('mn', value);
    return group;
  };

  const math = mathElement('math');
  math.setAttribute('display', display ? 'block' : 'inline');
  math.classList.add('math-expression');
  math.append(parseSequence());
  parent.append(math);
}

function appendMarkdownStyledText(parent, text) {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\n]+\*|_[^_\n]+_)/g;
  let cursor = 0;
  for (const match of String(text).matchAll(pattern)) {
    if (match.index > cursor) parent.append(document.createTextNode(text.slice(cursor, match.index)));
    const token = match[0];
    let node;
    if (token.startsWith('**') || token.startsWith('__')) {
      node = document.createElement('strong'); node.textContent = token.slice(2, -2);
    } else if (token.startsWith('`')) {
      node = document.createElement('code'); node.textContent = token.slice(1, -1);
    } else {
      node = document.createElement('em'); node.textContent = token.slice(1, -1);
    }
    parent.append(node);
    cursor = match.index + token.length;
  }
  if (cursor < text.length) parent.append(document.createTextNode(text.slice(cursor)));
}

function appendMarkdownInline(parent, text) {
  const source = String(text || '');
  const pattern = /\\\[([\s\S]*?)\\\]|\\\(([\s\S]*?)\\\)|\$\$([\s\S]*?)\$\$/g;
  let cursor = 0;
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) appendMarkdownStyledText(parent, source.slice(cursor, match.index));
    const display = match[1] !== undefined || match[3] !== undefined;
    appendMathExpression(parent, match[1] ?? match[2] ?? match[3], display);
    cursor = match.index + match[0].length;
  }
  if (cursor < source.length) appendMarkdownStyledText(parent, source.slice(cursor));
}

function appendMarkdown(parent, markdown) {
  const lines = String(markdown || '').replace(/\r\n?/g, '\n').split('\n');
  const isBlockStart = (line) => /^(#{1,6}\s|\s*[-*+]\s+|\s*\d+\.\s+|>\s?|```|---+\s*$)/.test(line);
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }
    if (line.startsWith('```')) {
      index += 1;
      const code = [];
      while (index < lines.length && !lines[index].startsWith('```')) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      const pre = document.createElement('pre'); const body = document.createElement('code');
      body.textContent = code.join('\n'); pre.append(body); parent.append(pre); continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      const element = document.createElement(`h${Math.min(6, Math.max(2, heading[1].length + 1))}`);
      appendMarkdownInline(element, heading[2]); parent.append(element); index += 1; continue;
    }
    if (/^\s*[-*+]\s+/.test(line) || /^\s*\d+\.\s+/.test(line)) {
      const ordered = /^\s*\d+\.\s+/.test(line);
      const list = document.createElement(ordered ? 'ol' : 'ul');
      while (index < lines.length && (ordered ? /^\s*\d+\.\s+/ : /^\s*[-*+]\s+/).test(lines[index])) {
        const item = document.createElement('li');
        appendMarkdownInline(item, lines[index++].replace(/^\s*(?:[-*+]|\d+\.)\s+/, ''));
        list.append(item);
      }
      parent.append(list); continue;
    }
    if (/^>\s?/.test(line)) {
      const quote = document.createElement('blockquote');
      while (index < lines.length && /^>\s?/.test(lines[index])) {
        const paragraph = document.createElement('p');
        appendMarkdownInline(paragraph, lines[index++].replace(/^>\s?/, ''));
        quote.append(paragraph);
      }
      parent.append(quote); continue;
    }
    if (/^---+\s*$/.test(line)) { parent.append(document.createElement('hr')); index += 1; continue; }
    const paragraph = document.createElement('p');
    const parts = [];
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines[index])) parts.push(lines[index++].trim());
    if (!parts.length) { parts.push(lines[index++].trim()); }
    appendMarkdownInline(paragraph, parts.join(' ')); parent.append(paragraph);
  }
}

function lessonMarkdown(content, title) {
  const text = String(content || '').trim();
  if (!text) return '';
  if (/^(?:#{1,6}\s|\s*[-*+]\s+|\s*\d+\.\s+)/m.test(text)) return text;
  return `# ${title || 'Lesson'}\n\n## Explanation\n\n${text}`;
}

function renderLesson(card, lesson) {
  if (!lesson) return;
  if (typeof lesson === 'string') {
    const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
    appendMarkdown(box, lessonMarkdown(lesson, 'Lesson')); card.append(box); return;
  }
  if (lesson.format === 'plain' || lesson.format === 'markdown') {
    const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
    if (Array.isArray(lesson.warnings) && lesson.warnings.length) {
      const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.textContent = lesson.warnings.join(' '); box.append(warn);
    }
    const content = lesson.markdown || lesson.sections?.[0]?.content || '';
    appendMarkdown(box, lessonMarkdown(content, lesson.title)); card.append(box); return;
  }
  const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
  if (Array.isArray(lesson.warnings) && lesson.warnings.length) {
    const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.textContent = lesson.warnings.join(' '); box.append(warn);
  }
  if (lesson.introduction) appendMarkdown(box, lesson.introduction);
  for (const section of lesson.sections || []) {
    const sec = document.createElement('section'); sec.className = 'lesson-section';
    const title = document.createElement('h4'); title.textContent = section.title || 'Section'; sec.append(title);
    if (Array.isArray(section.atom_ids) && section.atom_ids.length) {
      const meta = document.createElement('div'); meta.className = 'lesson-atoms'; meta.textContent = `Teaches: ${section.atom_ids.join(', ')}`; sec.append(meta);
    }
    appendMarkdown(sec, section.content || '');
    if (Array.isArray(section.formulas) && section.formulas.length) {
      const formula = document.createElement('pre'); formula.className = 'lesson-formula'; formula.textContent = section.formulas.join('\n'); sec.append(formula);
    }
    appendLines(sec, 'Examples', section.examples);
    if (Array.isArray(section.source_refs) && section.source_refs.length) {
      const src = document.createElement('div'); src.className = 'lesson-sources'; src.textContent = `Sources: ${section.source_refs.join(', ')}`; sec.append(src);
    }
    box.append(sec);
  }
  appendLines(box, 'Worked examples', lesson.worked_examples);
  appendLines(box, 'Common mistakes', lesson.common_mistakes);
  appendLines(box, 'Summary', lesson.summary);
  appendLines(box, 'Key takeaways', lesson.key_takeaways);
  if (Array.isArray(lesson.sources) && lesson.sources.length) {
    const src = document.createElement('div'); src.className = 'lesson-sources';
    src.textContent = `Sources: ${lesson.sources.map(item => item.ref || `Page ${item.page}`).join(', ')}`;
    box.append(src);
  }
  card.append(box);
}

function renderExpansion(card, expansion) {
  const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
  const heading = document.createElement('h4'); heading.textContent = 'Extra explanation'; box.append(heading);
  if (expansion.introduction) { const intro = document.createElement('p'); intro.textContent = expansion.introduction; box.append(intro); }
  appendLines(box, 'Key points', expansion.key_points);
  if (expansion.example) { const example = document.createElement('p'); example.textContent = `Example: ${expansion.example}`; box.append(example); }
  if (expansion.practice) { const practice = document.createElement('p'); practice.textContent = `Practice: ${expansion.practice}`; box.append(practice); }
  if (expansion.answer) { const answer = document.createElement('p'); answer.textContent = `Answer: ${expansion.answer}`; box.append(answer); }
  if (expansion.content) { const content = document.createElement('p'); content.textContent = expansion.content; box.append(content); }
  card.append(box);
}

function appendChapterQuiz(card, chapter) {
  if (chapter.quiz) {
    const quiz = document.createElement('div'); quiz.className = 'atom-test';
    const quizHeading = document.createElement('h3');
    quizHeading.textContent = `Chapter ${chapter.index + 1} quiz · ${chapter.quiz.questions.length} questions`;
    quiz.append(quizHeading);
    chapter.quiz.questions.forEach((q, index) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `chapter-${index}`; radio.value = letter; radio.checked = chapterAnswers[index] === letter;
        radio.addEventListener('change', () => { chapterAnswers[index] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      quiz.append(block);
    });
    const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
    submit.disabled = courseBusy || chapterAnswers.filter(Boolean).length !== chapter.quiz.questions.length;
    quiz.append(submit); card.append(quiz);
  } else if (chapter.complete && !chapter.quiz_complete) {
    const quiz = document.createElement('div'); quiz.className = 'course-final';
    quiz.textContent = `Chapter ${chapter.index + 1} complete. Pass the chapter quiz to unlock the next chapter.`;
    quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
    card.append(quiz);
  }
  if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
  if (chapterResult?.review) {
    const score = document.createElement('h3'); score.textContent = `Chapter quiz score: ${chapterResult.score}%`; card.append(score);
    chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); row.textContent = `${index + 1}. Your answer: ${item.selected} · Correct: ${item.answer}. ${item.explanation}`; card.append(row); });
    if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = 'Score at least 80% to unlock the next chapter.'; card.append(hint); }
  }
  if (chapter.quiz_complete) {
    const nextChapter = roadmap.chapters[chapter.index + 1];
    if (nextChapter) card.append(courseButton(`Start chapter ${nextChapter.index + 1}: ${nextChapter.title}`, () => {
      selectedAtomId = nextChapter.atom_ids[0]; selectedUnitId = null; atomResult = null; chapterResult = null; chapterAnswers = [];
      renderRoadmap(); renderCourse();
    }, true));
  }
}

function ensureChapterPlan(chapter) {
  const chat = activeChat();
  if (!chat?.documentId || courseBusy || !roadmap?.adaptive?.enabled) return;
  const key = `${chat.id}:${chat.documentId}:${chapter.title}`;
  if (planBootstraps.has(key)) return;
  planBootstraps.add(key);
  roadmapRequest('teaching_plan', { chapter: chapter.title })
    .then(result => {
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
      rememberRoadmap(chat, result); renderRoadmap(); renderCourse();
    })
    .catch(error => { roadmapCaption.textContent = error.message; });
}

function renderSocraticTest(card, atom) {
  const test = atom.test;
  const form = document.createElement('section'); form.className = 'atom-test socratic-test';
  const heading = document.createElement('h3');
  heading.textContent = `Socratic learning · Question ${test.question_index + 1} of ${test.question_count}`;
  form.append(heading);
  const intro = document.createElement('p'); intro.className = 'socratic-instructions';
  intro.textContent = 'Explain your thinking. Your tutor will ask a follow-up, then score your understanding.';
  form.append(intro);
  (test.dialogue || []).forEach((item, index) => {
    const block = document.createElement('div'); block.className = 'socratic-dialogue';
    block.append(
      socraticMessage(`Tutor · Question ${index + 1}`, item.question, 'tutor'),
      socraticMessage('You', item.answer, 'learner'),
      socraticMessage('Tutor · Follow-up', item.probe, 'tutor'),
      socraticMessage('You · Reflection', item.reflection, 'learner'),
    );
    form.append(block);
  });
  if (test.phase === 'probe') {
    form.append(socraticMessage('You · Your previous answer', test.current_answer, 'learner'));
    form.append(socraticMessage('Tutor · Feedback', test.feedback || 'Thanks for sharing your reasoning.', 'tutor'));
    form.append(socraticMessage('Tutor · Follow-up question', test.probe || 'What evidence supports your answer?', 'tutor follow-up'));
  } else {
    form.append(socraticMessage('Tutor · Question', test.question || 'Explain this idea in your own words.', 'tutor prompt'));
  }
  const input = document.createElement('textarea');
  input.rows = 4; input.maxLength = 3000; input.placeholder = 'Write your answer…';
  input.setAttribute('aria-label', 'Your Socratic answer'); form.append(input);
  const switchControls = document.createElement('div'); switchControls.className = 'socratic-switch-controls';
  switchControls.append(courseButton('Switch to standard test', () => courseAction('atom_test', { replace: true })));
  appendCourseActionError(switchControls, ['atom_test']); form.append(switchControls);
  const submit = courseButton(test.phase === 'probe' && test.question_index + 1 === test.question_count ? 'Finish Socratic assessment' : 'Continue',
    () => courseAction('socratic_reply', { test_id: test.id, answer: input.value }), true);
  submit.disabled = courseBusy; form.append(submit);
  appendCourseActionError(form, ['socratic_reply']);
  card.append(form);
}

function renderUnitCourse(atom, chapter, unit) {
  const card = document.createElement('div'); card.className = 'course-card';
  const index = chapter.units.findIndex(item => item.unit_id === unit.unit_id);
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = `Chapter ${chapter.index + 1} · Unit ${index + 1} of ${chapter.units.length} · ${unit.status.replace('_', ' ')}`;
  card.append(heading);
  const title = document.createElement('h3'); title.textContent = unit.title; card.append(title);
  const meta = document.createElement('div'); meta.className = 'unit-meta';
  const depth = document.createElement('span'); depth.className = `depth-badge ${unit.teaching_depth}`; depth.textContent = depthLabel(unit.teaching_depth);
  const minutes = document.createElement('span'); minutes.textContent = `${unit.estimated_minutes} min`;
  const concepts = document.createElement('span'); concepts.textContent = `${unit.atom_ids.length} concept${unit.atom_ids.length === 1 ? '' : 's'}`;
  meta.append(depth, minutes, concepts);
  if (unit.optional_enrichment) { const optional = document.createElement('span'); optional.textContent = 'Optional enrichment'; meta.append(optional); }
  card.append(meta);
  if (chapter.plan?.stale) { const warn = document.createElement('p'); warn.className = 'lesson-warning'; warn.textContent = 'This teaching plan may be out of date; your progress is preserved.'; card.append(warn); }
  const progress = roadmap.progress || {};
  const dual = document.createElement('p'); dual.className = 'progress-dual';
  dual.textContent = `Teaching units: ${progress.units_complete ?? 0}/${progress.units_total ?? chapter.units.length} completed · Learning atoms: ${progress.atoms_complete ?? 0}/${progress.atoms_total ?? roadmap.atoms.length} mastered`;
  card.append(dual);
  const list = document.createElement('div'); list.className = 'concept-list';
  const listTitle = document.createElement('h4'); listTitle.textContent = 'Concepts in this unit'; list.append(listTitle);
  const chips = document.createElement('div'); chips.className = 'atom-chips';
  for (const atomId of unit.atom_ids) {
    const item = roadmap.atoms.find(candidate => candidate.node_id === atomId);
    if (!item) continue;
    const chip = document.createElement('button'); chip.type = 'button';
    chip.className = `atom-chip${item.node_id === selectedAtomId ? ' selected' : ''}${item.status === 'complete' ? ' complete' : ''}`;
    const score = item.score != null ? ` · ${item.score}%` : '';
    chip.textContent = `${item.title} · ${item.status.replace('_', ' ')}${score}`;
    chip.disabled = courseBusy || item.locked;
    chip.addEventListener('click', () => {
      selectedAtomId = item.node_id; selectedUnitId = unit.unit_id;
      atomAnswers = []; atomResult = null; renderRoadmap(); renderCourse();
    });
    chips.append(chip);
  }
  list.append(chips); card.append(list);
  renderLesson(card, unit.lesson);
  const controls = document.createElement('div'); controls.className = 'course-controls';
  if (!unit.lesson) {
    controls.append(courseButton('Teach this unit', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title }), true));
  } else {
    controls.append(courseButton('Rework · explain again', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title, force: true })));
    if (!atom.test) {
      controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
      controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
    }
  }
  const weak = (atom.score != null && atom.score < 80) || atom.status === 'needs_review';
  if (unit.lesson && weak) controls.append(courseButton('Explain this concept more', () => courseAction('expand_atom', { node_id: atom.node_id, reason: 'review' })));
  card.append(controls);
  appendCourseActionError(card, ['teach_unit', 'expand_atom', 'atom_test', 'socratic_test']);
  if (atom.expansion) renderExpansion(card, atom.expansion);
  if (atom.test) {
    if (atom.test.mode === 'socratic') {
      renderSocraticTest(card, atom);
      renderAtomTestHistory(card, atom);
      appendNextAtomButton(card, atom);
      appendChapterQuiz(card, chapter);
      courseView.append(card);
      return;
    }
    const form = document.createElement('div'); form.className = 'atom-test';
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test · ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, qIndex) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${qIndex + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `atom-${qIndex}`; radio.value = letter; radio.checked = atomAnswers[qIndex] === letter;
        radio.addEventListener('change', () => { atomAnswers[qIndex] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.disabled = courseBusy || atomAnswers.filter(Boolean).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  appendNextAtomButton(card, atom);
  appendChapterQuiz(card, chapter);
  courseView.append(card);
}

function renderCourse() {
  courseView.replaceChildren();
  const chat = activeChat();
  renderLearningStart();
  if (!chat?.documentId) {
    courseView.hidden = true; atomNavigator.hidden = true; atomFullList.hidden = true;
    return;
  }
  courseView.hidden = false;
  if (activeQuiz) { atomNavigator.hidden = true; atomFullList.hidden = true; renderQuiz(); return; }
  if (chat.openingChoicePending) {
    atomNavigator.hidden = true; atomFullList.hidden = true;
    courseView.replaceChildren(loadingState('Starting your course…'));
    return;
  }
  const knowledgeGraph = chat.courseMode === 'knowledge_graph' || roadmap?.mode === 'knowledge_graph';
  if (knowledgeGraph && !['no', 'complete'].includes(chat.initialKnowledgeChoice)) {
    renderAtomNavigator();
    if (showAtomList && roadmap?.atoms?.length) { courseView.hidden = true; return; }
    courseView.hidden = false;
    courseView.textContent = chat.initialKnowledgeChoice === 'yes'
      ? 'Complete the opening quiz to continue to the course.'
      : 'Waiting for your choice: “I’m new” or “I know some of it.”';
    if (roadmapLoads.has(roadmapKey(chat))) courseView.append(loadingState('Preparing the atom list in the background…'));
    return;
  }
  if (!roadmap) {
    atomNavigator.hidden = true; atomFullList.hidden = true;
    courseView.replaceChildren(loadingState('Loading the course atoms…'));
    return;
  }
  if (courseBusy) courseView.append(loadingState(activeCourseAction === 'socratic_reply' ? 'Your tutor is thinking…' : 'Working on your course…'));
  renderAtomNavigator();
  if (showAtomList) { courseView.hidden = true; return; }
  courseView.hidden = false;
  const linear = roadmap.mode === 'linear';
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = linear || onboardingState.status === 'complete';
  if (!chaptersMode) { renderOnboarding(); return; }
  const atom = roadmap.atoms.find(item => item.node_id === selectedAtomId);
  if (!atom) { courseView.textContent = 'No atoms are available in this graph.'; return; }
  const chapter = chaptersMode ? roadmap.chapters.find(item => item.title === atom.chapter) : null;
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null && chapter.unlocked) ensureChapterPlan(chapter);
  const adaptiveUnit = chapter && Array.isArray(chapter.units) && atom.unit_id
    ? chapter.units.find(unit => unit.unit_id === atom.unit_id) : null;
  if (adaptiveUnit) { renderUnitCourse(atom, chapter, adaptiveUnit); return; }
  const card = document.createElement('div'); card.className = 'course-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = chaptersMode && chapter
    ? `Chapter ${chapter.index + 1} · Atom ${chapter.atom_ids.indexOf(atom.node_id) + 1} of ${chapter.atom_ids.length} · ${atom.status.replace('_', ' ')}`
    : `Stages 2–3 · Atom ${roadmap.atoms.indexOf(atom) + 1} of ${roadmap.atoms.length} · ${atom.status.replace('_', ' ')}`;
  const title = document.createElement('h3'); title.textContent = atom.title;
  const objective = document.createElement('p'); objective.textContent = atom.objective;
  card.append(heading, title, objective);
  const metadata = document.createElement('div'); metadata.className = 'selected-atom-metadata';
  const metadataValues = [
    atom.type && `Type: ${atom.type}`,
    atom.estimated_time_min && `Estimated time: ${atom.estimated_time_min} min`,
    atom.difficulty_weight != null && `Difficulty: ${atom.difficulty_weight}`,
    atom.prerequisites?.length && `Prerequisites: ${atom.prerequisites.join(', ')}`,
    atom.source_chunk_ids?.length && `Source chunks: ${atom.source_chunk_ids.join(', ')}`,
  ].filter(Boolean);
  if (metadataValues.length) { metadata.textContent = metadataValues.join(' · '); card.append(metadata); }
  const goals = !linear && Array.isArray(roadmap.onboarding?.profile?.goals)
    ? roadmap.onboarding.profile.goals : [];
  if (goals.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    note.textContent = `Your plan focuses on: ${goals.join(', ')}`;
    card.append(note);
  }
  const skipped = !linear && Array.isArray(roadmap.onboarding?.skipped) ? roadmap.onboarding.skipped : [];
  if (skipped.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    const titles = skipped.slice(0, 3).map(item => item.title).join(', ');
    note.textContent = `Skipped ${skipped.length} atom${skipped.length === 1 ? '' : 's'} that do not serve your goals: ${titles}${skipped.length > 3 ? ', …' : ''}`;
    card.append(note);
  }
  if (chapter?.why) {
    const why = document.createElement('p'); why.className = 'quiz-origin';
    why.textContent = chapter.why; card.append(why);
  }
  if (atom.locked) {
    const locked = document.createElement('p'); locked.className = 'course-error';
    locked.textContent = 'Finish the previous chapter’s quiz to unlock this chapter.';
    card.append(locked); courseView.append(card); return;
  }
  if (atom.lesson) renderLesson(card, atom.lesson);
  const controls = document.createElement('div'); controls.className = 'course-controls';
  controls.append(courseButton(atom.lesson ? 'Rework · explain again' : 'Teach this atom', () => courseAction('teach'), true));
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null) {
    controls.append(courseButton('Build teaching plan', () => courseAction('teaching_plan', { chapter: chapter.title })));
  }
  if (atom.lesson && !atom.test) {
    controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
    controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
  }
  card.append(controls);
  appendCourseActionError(card, ['teach', 'teaching_plan', 'expand_atom', 'atom_test', 'socratic_test']);
  if (atom.test) {
    if (atom.test.mode === 'socratic') {
      renderSocraticTest(card, atom);
      renderAtomTestHistory(card, atom);
      appendNextAtomButton(card, atom);
      if (chaptersMode && chapter) appendChapterQuiz(card, chapter);
      if (roadmap.ready_for_final) {
        const final = document.createElement('div'); final.className = 'course-controls';
        final.textContent = roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.';
        if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
        if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = 'Download final-quiz.md'; final.append(link); }
        card.append(final);
      }
      courseView.append(card);
      return;
    }
    const form = document.createElement('div'); form.className = 'atom-test';
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test · ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, index) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `atom-${index}`; radio.value = letter; radio.checked = atomAnswers[index] === letter;
        radio.addEventListener('change', () => { atomAnswers[index] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.disabled = courseBusy || atomAnswers.filter(Boolean).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  if (chaptersMode && chapter) {
    if (chapter.quiz) {
      const quiz = document.createElement('div'); quiz.className = 'atom-test';
      const quizHeading = document.createElement('h3');
      quizHeading.textContent = `Chapter ${chapter.index + 1} quiz · ${chapter.quiz.questions.length} questions`;
      quiz.append(quizHeading);
      chapter.quiz.questions.forEach((q, index) => {
        const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
        if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
        for (const letter of 'ABCD') {
          const label = document.createElement('label'); label.className = 'quiz-option';
          const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `chapter-${index}`; radio.value = letter; radio.checked = chapterAnswers[index] === letter;
          radio.addEventListener('change', () => { chapterAnswers[index] = letter; renderCourse(); });
          const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
        }
        quiz.append(block);
      });
      const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
      submit.disabled = courseBusy || chapterAnswers.filter(Boolean).length !== chapter.quiz.questions.length;
      quiz.append(submit); card.append(quiz);
    } else if (chapter.complete && !chapter.quiz_complete) {
      const quiz = document.createElement('div'); quiz.className = 'course-final';
      quiz.textContent = `Chapter ${chapter.index + 1} complete. Pass the chapter quiz to unlock the next chapter.`;
      quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
      card.append(quiz);
    }
    if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
    if (chapterResult?.review) {
      const score = document.createElement('h3'); score.textContent = `Chapter quiz score: ${chapterResult.score}%`; card.append(score);
      chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); row.textContent = `${index + 1}. Your answer: ${item.selected} · Correct: ${item.answer}. ${item.explanation}`; card.append(row); });
      if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = 'Score at least 80% to unlock the next chapter.'; card.append(hint); }
    }
    if (chapter.quiz_complete) {
      const nextChapter = roadmap.chapters[chapter.index + 1];
      if (nextChapter) card.append(courseButton(`Start chapter ${nextChapter.index + 1}: ${nextChapter.title}`, () => {
        selectedAtomId = nextChapter.atom_ids[0]; atomResult = null; chapterResult = null; chapterAnswers = [];
        renderRoadmap(); renderCourse();
      }, true));
    }
  }
  appendNextAtomButton(card, atom);
  if (roadmap.ready_for_final) {
    const final = document.createElement('div'); final.className = 'course-final';
    final.textContent = roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.';
    if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
    if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = 'Download final-quiz.md'; final.append(link); }
    card.append(final);
  }
  courseView.append(card);
}

function renderQuiz() {
  if (activeChat()) {
    activeChat().quiz = activeQuiz?.loading ? null : activeQuiz;
    saveWorkspace();
  }
  if (!activeQuiz) return;
  courseView.hidden = false;
  courseView.replaceChildren();
  const card = document.createElement('section');
  card.className = 'quiz-card';
  const heading = document.createElement('div');
  heading.className = 'quiz-progress';
  heading.textContent = activeQuiz.error ? 'Quiz unavailable' : activeQuiz.review
    ? `Results · ${activeQuiz.result.score} of ${activeQuiz.result.total} correct`
    : `Question ${activeQuiz.index + 1} of ${activeQuiz.questions.length}`;
  card.append(heading);
  if (activeQuiz.loading) {
    const p = document.createElement('p'); p.textContent = 'Preparing questions from the full document…'; card.append(p);
  } else if (activeQuiz.error) {
    const p = document.createElement('p'); p.textContent = activeQuiz.error; card.append(p);
  } else if (activeQuiz.review) {
    const score = document.createElement('h3'); score.textContent = `You scored ${activeQuiz.result.score}/${activeQuiz.result.total}`; card.append(score);
    activeQuiz.questions.forEach((q, i) => {
      const block = document.createElement('article'); block.className = 'quiz-review';
      const prompt = document.createElement('strong'); appendMarkdownInline(prompt, `${i + 1}. ${q.question}`);
      const details = document.createElement('p');
      const answer = activeQuiz.result.review[i];
      details.textContent = `Your answer: ${answer.selected} · Correct answer: ${answer.answer}${answer.explanation ? ` — ${answer.explanation}` : ''}`;
      block.append(prompt, details); card.append(block);
    });
    const reportName = activeQuiz.final ? 'final-quiz.md' : 'quiz.md';
    const link = document.createElement('a'); link.className = 'quiz-report-link'; link.href = activeQuiz.result.report_url; link.download = reportName; link.textContent = `Download ${reportName}`; card.append(link);
    card.append(courseButton(activeQuiz.final ? 'Return to the course' : 'Continue to the atoms', () => {
      const wasFinal = activeQuiz.final;
      activeQuiz = null;
      if (activeChat()) activeChat().quiz = null;
      showAtomList = false;
      if (!wasFinal) {
        courseNotification('Opening quiz complete. Preparing your onboarding questions.');
        if (roadmap?.mode === 'knowledge_graph') void onboardingAction('onboarding_start');
      }
      saveChatView();
      if (wasFinal || roadmap?.mode !== 'knowledge_graph') loadRoadmap();
    }, true));
  } else {
    const q = activeQuiz.questions[activeQuiz.index];
    const title = document.createElement('h3'); appendMarkdownInline(title, q.question); card.append(title);
    const options = document.createElement('div'); options.className = 'quiz-options';
    for (const letter of 'ABCD') {
      const label = document.createElement('label'); label.className = 'quiz-option';
      const radio = document.createElement('input'); radio.type = 'radio'; radio.name = 'quiz-answer'; radio.value = letter; radio.checked = activeQuiz.answers[activeQuiz.index] === letter;
      radio.addEventListener('change', () => { activeQuiz.answers[activeQuiz.index] = letter; renderQuiz(); });
      const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`);
      label.append(radio, text); options.append(label);
    }
    card.append(options);
    const controls = document.createElement('div'); controls.className = 'quiz-controls';
    if (activeQuiz.index > 0) { const back = document.createElement('button'); back.type = 'button'; back.textContent = 'Previous'; back.addEventListener('click', () => { activeQuiz.index--; renderQuiz(); }); controls.append(back); }
    const next = document.createElement('button'); next.type = 'button'; next.className = 'primary'; next.textContent = activeQuiz.index === activeQuiz.questions.length - 1 ? 'Finish quiz' : 'Next';
    next.disabled = !activeQuiz.answers[activeQuiz.index];
    next.addEventListener('click', async () => {
      if (activeQuiz.index < activeQuiz.questions.length - 1) { activeQuiz.index++; renderQuiz(); return; }
      next.disabled = true; next.textContent = 'Reviewing…';
      const quizState = activeQuiz, chat = activeChat();
      try {
        quizState.result = await quizRequest(quizState.final ? 'final_quiz_submit' : 'quiz_submit', { quiz_id: quizState.quizId, answers: quizState.answers });
        quizState.review = true;
        if (!quizState.final) {
          chat.initialKnowledgeChoice = 'complete';
          roadmapCache.delete(roadmapKey(chat));
          void preloadRoadmap(chat, true);
        }
        if (quizState.final) chat.finalQuizReport = quizState.result.report_url; else chat.quizReport = quizState.result.report_url;
        const savedDoc = savedDocs.find(doc => doc.id === chat?.documentId);
        if (savedDoc && !quizState.final) savedDoc.quizReport = quizState.result.report_url;
        saveWorkspace();
        const upload = uploads.find(item => item.chatId === chat.id);
        if (upload && !quizState.final) upload.quizReport = quizState.result.report_url;
        saveWorkspace();
        if (activeChatId === chat.id) renderFiles();
      } catch (error) { quizState.error = error.message; }
      if (activeChatId === chat.id) renderQuiz();
    }); controls.append(next); card.append(controls);
  }
  courseView.append(card);
}

async function startQuiz(final = false) {
  const chat = activeChat();
  activeQuiz = { loading: true, final, index: 0, answers: [], questions: [] };
  renderLearningStart();
  renderQuiz();
  try {
    const quiz = await quizRequest(final ? 'final_quiz_generate' : 'quiz_generate');
    chat.quiz = { quizId: quiz.quiz_id, final, questions: quiz.questions, answers: [], index: 0, review: false };
    if (!final) courseNotification('Opening quiz is ready. Finish it to start the course.');
  } catch (error) {
    chat.quiz = { error: error.message, final, questions: [], answers: [] };
    if (!final) chat.initialKnowledgeChoice = null;
  }
  if (activeChatId === chat.id) { activeQuiz = chat.quiz; renderLearningStart(); renderQuiz(); }
  else saveWorkspace();
}

input.addEventListener('change', event => {
  addFiles(Array.from(event.target.files || []));
  input.value = '';
});
graphImportButton.addEventListener('click', () => graphFileInput.click());
graphFileInput.addEventListener('change', async () => {
  const file = graphFileInput.files?.[0];
  graphFileInput.value = '';
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) { notice.textContent = 'Graph files must be smaller than 20 MB.'; return; }
  graphImportButton.disabled = true;
  graphImportButton.textContent = 'Importing graph…';
  notice.textContent = 'Validating the graph and publishing it to Neo4j…';
  try {
    const response = await fetch('/api/graph-upload', { method: 'POST', headers: {
      'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name)
    }, body: file });
    const responseText = await response.text();
    let body;
    try { body = JSON.parse(responseText); }
    catch { throw new Error(/method not allowed|not found/i.test(responseText)
      ? 'The running server does not have the graph import route yet. Restart the LMS backend, then try again.'
      : `The server returned an unexpected response (${response.status}).`); }
    if (!response.ok) throw new Error(body.error || 'The graph import failed.');
    const chat = createChat(file.name, body.document_id);
    chat.documentId = body.document_id;
    chat.courseMode = 'knowledge_graph';
    chat.initialKnowledgeChoice = null;
    chat.courseName = file.name.replace(/\.[^.]+$/, '');
    const csvBlob = new Blob([body.csv], { type: 'text/csv;charset=utf-8' });
    const item = { file, sourceUrl: body.source_url, result: { url: body.download_url, name: `${file.name.replace(/\.[^.]+$/, '')}-graph.csv`, size: csvBlob.size, mode: 'knowledge_graph', documentId: body.document_id }, state: 'Graph imported', chatId: chat.id };
    item.id = chat.id;
    uploads.unshift(item); selected = item;
    storeFile(`${item.id}:source`, file).catch(error => { notice.textContent = `Could not save ${file.name}: ${error.message}`; });
    courseName.value = file.name.replace(/\.[^.]+$/, '');
    saveChatView();
    const saved = savedDocs.find(doc => doc.id === body.document_id);
    if (saved) { saved.name = file.name; saved.graphDownloadUrl = body.download_url; saved.sourceUrl = body.source_url; saved.mode = 'knowledge_graph'; }
    else savedDocs.unshift({ id: body.document_id, name: file.name, graphDownloadUrl: body.download_url, sourceUrl: body.source_url, mode: 'knowledge_graph' });
    processButton.disabled = true;
    showAtomList = false;
    saveWorkspace(); renderChats(); renderDocumentOptions(); renderAgentMessages(); renderCourse(); renderFiles();
    renderGraphPreview(); renderRoadmapPreview(); void setupCourseWindow(chat);
    const cycleNote = body.removed_cycle_edges ? ` Removed ${body.removed_cycle_edges} cycle-forming link${body.removed_cycle_edges === 1 ? '' : 's'}.` : '';
    notice.textContent = `Imported ${body.nodes} nodes and ${body.edges} edges.${cycleNote} The graph is ready in the agent, quiz, and graph view.`;
  } catch (error) { notice.textContent = error.message; }
  finally { graphImportButton.disabled = false; graphImportButton.textContent = 'Import an existing graph'; }
});
for (const eventName of ['dragenter', 'dragover']) uploadBox.addEventListener(eventName, event => {
  event.preventDefault();
  uploadBox.classList.add('dragging');
});
for (const eventName of ['dragleave', 'drop']) uploadBox.addEventListener(eventName, event => {
  event.preventDefault();
  uploadBox.classList.remove('dragging');
});
uploadBox.addEventListener('drop', event => addFiles(Array.from(event.dataTransfer.files || [])));
processButton.addEventListener('click', async () => {
  if (!selected || selected.sourceUnavailable || processButton.disabled) return;
  const item = selected;
  const processingChatId = activeChatId;
  const name = courseName.value.trim();
  const mode = outputMode.value;
  const kind = documentKind.value;
  if (!name) {
    notice.textContent = 'Enter a course name before processing.';
    courseName.focus();
    return;
  }
  if (!dbReady) {
    notice.textContent = `The storage is not ready yet — fix the status message above before building the ${mode === 'linear' ? 'reading path' : 'graph'}.`;
    return;
  }
  if (item.missingFile) {
    processButton.disabled = true;
    processButton.textContent = 'Preparing file…';
    try {
      let file = item.id && await restoreFile(`${item.id}:source`);
      if (!file && item.sourceUrl) {
        const response = await fetch(item.sourceUrl);
        if (response.ok) file = new File([await response.blob()], item.file.name, { type: item.file.type || 'application/pdf', lastModified: item.file.lastModified || Date.now() });
      }
      if (!file) throw new Error('The saved PDF is missing. Upload it again to process it.');
      item.file = file;
      item.missingFile = false;
    } catch (error) {
      item.sourceUnavailable = true;
      if (activeChatId === processingChatId) { notice.textContent = error.message; updateProcessButton(); }
      renderFiles();
      return;
    }
  }
  processButton.disabled = true;
  if (activeChatId === processingChatId) processButton.textContent = 'Building…';
  item.state = 'Processing';
  const processingChat = chats.find(chat => chat.id === processingChatId);
  processingChat.progress = { stage: 'Uploading PDF', percent: 0, message: 'Sending the PDF to the server.' };
  saveWorkspace();
  resetProgressLog();
  const jobId = window.crypto?.randomUUID
    ? window.crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  showProgress({ stage: 'Uploading PDF', percent: 0, message: 'Sending the PDF to the server.' });
  notice.textContent = 'Processing has started. Progress and the current stage are shown below.';
  renderFiles();
  let keepWatching = true;
  const progressWatcher = watchProgress(jobId, () => keepWatching, processingChatId);
  try {
    const params = new URLSearchParams({ kind, name, mode });
    if (item.uploadPromise) await item.uploadPromise;
    const { blob, disposition, documentId, resultUrl } = await new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('POST', `/api/process?${params}`);
      request.responseType = 'blob';
      request.setRequestHeader('Content-Type', 'application/pdf');
      request.setRequestHeader('X-File-Name', encodeURIComponent(item.file.name));
      request.setRequestHeader('X-File-Last-Modified', String(item.file.lastModified || ''));
      request.setRequestHeader('X-File-Type', item.file.type || 'application/pdf');
      request.setRequestHeader('X-Job-Id', jobId);
      request.setRequestHeader('X-Chat-Id', processingChatId);
      request.upload.addEventListener('progress', event => {
        if (event.lengthComputable && activeChatId === processingChatId) showProgress({ stage: 'Uploading PDF', percent: 5 * event.loaded / event.total, message: `Uploading PDF: ${formatSize(event.loaded)} of ${formatSize(event.total)}.` });
      });
      request.addEventListener('load', async () => {
        if (request.status >= 200 && request.status < 300) {
          resolve({ blob: request.response, disposition: request.getResponseHeader('Content-Disposition') || '', documentId: request.getResponseHeader('X-Document-Id') || '', resultUrl: request.getResponseHeader('X-Result-Url') || '' });
          return;
        }
        let body = {};
        try { body = JSON.parse(await request.response.text()); } catch { /* use status fallback */ }
        reject(new Error([body.stage, body.error].filter(Boolean).join(': ') || `Processing failed (${request.status}).`));
      });
      request.addEventListener('error', () => reject(new Error('The server connection was lost while processing the PDF.')));
      request.addEventListener('abort', () => reject(new Error('PDF processing was cancelled.')));
      request.send(item.file);
    });
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const resultSuffix = mode === 'linear' ? '-reading-path.csv' : '-graph.csv';
    item.result = { url: resultUrl || URL.createObjectURL(blob), name: match?.[1] || `${name.replace(/[^a-z0-9_-]+/gi, '-')}${resultSuffix}`, size: blob.size, mode, documentId };
    if (resultUrl) item.sourceUrl = item.sourceUrl || `/api/file?id=${encodeURIComponent(item.id)}&kind=source`;
    storeFile(`${item.id}:result`, blob).catch(error => { notice.textContent = `Could not save the CSV: ${error.message}`; });
    item.state = 'Ready to download';
    const chat = chats.find(entry => entry.id === item.chatId);
    if (chat && documentId) {
      chat.documentId = documentId;
      chat.courseMode = mode;
      chat.initialKnowledgeChoice = null;
      chat.outline = null;
      const existing = savedDocs.find(doc => doc.id === documentId);
      if (existing) { existing.name = item.file.name; existing.sourceUrl = item.sourceUrl; existing.mode = mode; }
      else savedDocs.unshift({ id: documentId, name: item.file.name, sourceUrl: item.sourceUrl, mode });
      saveWorkspace();
      renderDocumentOptions();
      if (activeChatId === processingChatId) {
        renderAgentMessages(); renderCourse(); renderGraphPreview(); renderRoadmapPreview();
      }
    }
    saveWorkspace();
    const doneMessage = mode === 'linear'
      ? 'Linear course ready. Start teaching from the roadmap.'
      : 'Graph saved to Neo4j and CSV is ready.';
    processingChat.progress = { stage: 'Complete', percent: 100, message: doneMessage };
    saveWorkspace();
    if (activeChatId === processingChatId) {
      showProgress({ stage: 'Complete', percent: 100, message: doneMessage });
      notice.textContent = mode === 'linear'
        ? 'Linear course ready. Download the reading path CSV from the file list, then follow the roadmap.'
        : 'Graph stored in Neo4j. Download the CSV from the file list.';
    }
    renderFiles();
    void setupCourseWindow(processingChat);
  } catch (error) {
    item.state = 'Failed';
    processingChat.progress = { stage: 'Failed', percent: 0, message: error.message };
    saveWorkspace();
    if (activeChatId === processingChatId) {
      progressStage.textContent = 'Failed';
      progressMessage.textContent = error.message;
      notice.textContent = error.message;
    }
  } finally {
    keepWatching = false;
    await progressWatcher;
    if (activeChatId === processingChatId) updateProcessButton();
    processButton.disabled = !selected || selected.sourceUnavailable || selected.state === 'Processing' || !selected.file.name.toLowerCase().endsWith('.pdf');
    renderFiles();
  }
});
document.getElementById('new-chat').addEventListener('click', () => {
  createChat('New chat');
  selected = null;
  renderSelectedFileName();
  courseName.value = '';
  processButton.disabled = true;
});

agentDocument.addEventListener('change', () => {
  const chat = activeChat();
  if (!chat) return;
  chat.documentId = agentDocument.value;
  const doc = savedDocs.find(entry => entry.id === chat.documentId);
  chat.courseMode = doc?.mode || null;
  if (doc && (!chat.title || chat.title === 'New chat')) chat.title = doc.name;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  roadmap = null; selectedAtomId = null; atomResult = null; activeQuiz = null;
  showAtomList = false;
  chat.quiz = null; chat.selectedAtomId = null;
  chat.initialKnowledgeChoice = null;
  saveWorkspace();
  renderLearningStart();
  renderCourse();
  renderGraphPreview();
  renderRoadmapPreview();
  void setupCourseWindow(chat);
});

agentForm.addEventListener('submit', async event => {
  event.preventDefault();
  const chat = activeChat();
  const text = agentInput.value.trim();
  if (!text || !chat || !chat.documentId || pendingChats.has(chat.id) || agentSend.disabled) return;
  pendingChats.add(chat.id);
  chat.messages ||= [];
  chat.messages.push({ role: 'user', content: text });
  if (chat.title === 'New chat') chat.title = text.slice(0, 42);
  agentInput.value = '';
  chat.draft = '';
  agentSend.disabled = true;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  agentSend.disabled = true;
  try {
    const response = await fetch('/api/agent/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: chat.id, document_id: chat.documentId, messages: chat.messages })
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'The agent request failed.');
    chat.messages.push({ role: 'assistant', content: body.reply || 'The agent returned an empty response.' });
    if (body.tools?.includes('set_learning_scope')) {
      const scoped = await roadmapRequest('roadmap', {}, chat);
      rememberRoadmap(chat, scoped);
      if (!scoped.atoms.some(atom => atom.node_id === chat.selectedAtomId)) {
        chat.selectedAtomId = scoped.atoms.find(atom => !atom.locked)?.node_id || scoped.atoms[0]?.node_id || null;
      }
      if (activeChatId === chat.id) selectedAtomId = chat.selectedAtomId;
      chat.outline = {
        document_id: chat.documentId, course: scoped.course, mode: scoped.mode,
        topics: scoped.atoms.map(atom => ({ node_id: atom.node_id, title: atom.title, topic: atom.chapter || 'Course' })),
        chapters: (scoped.chapters || []).map(chapter => ({ title: chapter.title, atom_ids: chapter.atom_ids || [] })),
      };
      saveWorkspace();
      courseNotification(`Learning scope updated: ${scoped.atoms.length} atoms included; ${scoped.excluded_atoms?.length || 0} marked outside your scope.`);
      if (activeChatId === chat.id) {
        renderCourse(); renderRoadmap(); renderRoadmapPreview();
        if (!graphPanel.hidden) loadGraph(true);
        else renderGraphPreview();
      }
    }
  } catch (error) {
    chat.messages.push({ role: 'assistant', content: `Could not get an answer: ${error.message}` });
  } finally {
    pendingChats.delete(chat.id);
    saveWorkspace();
    if (activeChatId === chat.id) renderAgentMessages();
  }
});

agentInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    agentForm.requestSubmit();
  }
});

function graphFromRoadmap(data) {
  const atoms = data?.atoms || [];
  const excluded = data?.excluded_atoms || [];
  const titles = new Map(atoms.map(atom => [atom.node_id, atom.title]));
  const prerequisites = [];
  for (const atom of atoms) {
    for (const prerequisite of (Array.isArray(atom.prerequisites) ? atom.prerequisites : [])) {
      const id = typeof prerequisite === 'string' ? prerequisite : prerequisite?.node_id;
      const title = titles.get(id) || (typeof prerequisite === 'object' ? prerequisite?.title : null);
      if (title) prerequisites.push({ prerequisite: title, topic: atom.title });
    }
  }
  return { course: data?.course, topics: [
    ...atoms.map(atom => ({ node_id: atom.node_id, title: atom.title,
      topic: atom.chapter || atom.objective || '', learning_objective: atom.objective || '' })),
    ...excluded.map(atom => ({ ...atom, excluded: true, learning_objective: atom.reason || '' }))
  ], prerequisites };
}

async function loadGraph(showErrors = true, selectedNodeId = null) {
  const chat = activeChat();
  const content = document.getElementById('graph-content');
  const caption = document.getElementById('graph-caption');
  if (!chat?.documentId) {
    content.innerHTML = '<div class="empty-state">Choose a processed document in the agent chat first.</div>';
    caption.textContent = 'Select a processed document to inspect its topics and prerequisites.';
    return;
  }
  const key = chat.documentId;
  let graph = graphCache.get(key);
  if (!graph) {
    if (graphLoads.has(key)) return;
    graphLoads.add(key);
    caption.textContent = 'Loading graph topics…';
    content.replaceChildren(loadingState('Loading graph topics…'));
    try {
      const response = await fetch('/api/agent/graph', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_id: chat.documentId }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'The graph request failed.');
      graph = body.graph;
      if (!graph || !Array.isArray(graph.topics)) throw new Error('The graph response did not contain any topics.');
      graphCache.set(key, graph);
    } catch (error) {
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
      caption.textContent = showErrors ? error.message : 'The graph could not be loaded.';
      const retry = courseButton('Retry', () => loadGraph(true, selectedNodeId));
      const message = document.createElement('div');
      message.className = 'empty-state';
      message.textContent = caption.textContent;
      content.replaceChildren(message, retry);
      return;
    } finally { graphLoads.delete(key); }
  }
  try {
    if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
    const selectedTopic = graph.topics.find(topic => topic.node_id === selectedNodeId);
    const excludedById = new Map((roadmap?.excluded_atoms || []).map(atom => [atom.node_id, atom]));
    const edges = selectedTopic ? graph.prerequisites.filter(edge => edge.topic === selectedTopic.title || edge.prerequisite === selectedTopic.title) : graph.prerequisites;
    caption.textContent = selectedTopic ? `${selectedTopic.title} · ${edges.length} related links`
      : `${graph.course || 'Course'} · ${graph.topics.length} topics · ${edges.length} prerequisite links`;
    const list = document.createElement('div');
    list.className = 'graph-topic-list';
    if (selectedTopic) {
      list.append(courseButton('Back to topic names', () => renderGraphPreview()));
      if (!excludedById.has(selectedTopic.node_id)) {
        list.append(courseButton('Open this atom in the course', () => {
          selectAtom(selectedTopic.node_id);
          graphPanel.hidden = true;
          document.getElementById('graph-toggle').setAttribute('aria-expanded', 'false');
          saveChatView();
        }, true));
      }
    }
    for (const topic of selectedTopic ? [selectedTopic] : graph.topics) {
      const row = document.createElement('article');
      const exclusion = excludedById.get(topic.node_id);
      row.className = `graph-topic${exclusion ? ' excluded' : ''}`;
      const title = document.createElement('strong');
      title.textContent = topic.title || 'Untitled topic';
      const objective = document.createElement('p');
      objective.textContent = topic.learning_objective || topic.topic || '';
      row.append(title, objective);
      if (exclusion) {
        const badge = document.createElement('span');
        badge.className = 'scope-badge';
        badge.textContent = 'User doesn’t want this atom';
        badge.title = exclusion.reason || 'Outside the learner’s requested scope.';
        row.append(badge);
      }
      list.append(row);
    }
    if (edges.length) {
      const heading = document.createElement('h3');
      heading.className = 'graph-edge-heading';
      heading.textContent = 'Prerequisites';
      list.append(heading);
      for (const edge of edges) {
        const row = document.createElement('div');
        row.className = 'graph-edge';
        row.textContent = `${edge.prerequisite} → ${edge.topic}`;
        list.append(row);
      }
    }
    content.replaceChildren(list);
  } catch (error) {
    if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
    renderGraphPreview();
    caption.textContent = showErrors ? error.message : 'Graph is not available yet.';
  }
}

document.getElementById('files-toggle').addEventListener('click', event => {
  const open = filesPanel.hidden;
  filesPanel.hidden = !open;
  graphPanel.hidden = true;
  roadmapPanel.hidden = true;
  event.currentTarget.setAttribute('aria-expanded', String(open));
  document.getElementById('graph-toggle').setAttribute('aria-expanded', 'false');
  document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
  saveChatView();
});
document.getElementById('graph-toggle').addEventListener('click', event => {
  const open = graphPanel.hidden;
  graphPanel.hidden = !open;
  roadmapPanel.hidden = true;
  document.getElementById('roadmap-toggle').setAttribute('aria-expanded', 'false');
  event.currentTarget.setAttribute('aria-expanded', String(open));
  saveChatView();
  if (open) loadGraph(true);
});
document.getElementById('roadmap-toggle').addEventListener('click', event => {
  const open = roadmapPanel.hidden;
  roadmapPanel.hidden = !open;
  graphPanel.hidden = true;
  document.getElementById('graph-toggle').setAttribute('aria-expanded', 'false');
  event.currentTarget.setAttribute('aria-expanded', String(open));
  saveChatView();
  if (open) {
    if (roadmap) renderRoadmap();
    else renderRoadmapPreview();
    scheduleOutline(activeChat());
  }
});
