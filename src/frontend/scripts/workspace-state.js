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

function errorNotification(message) {
  let container = document.getElementById('error-notifications');
  if (!container) {
    container = document.createElement('div');
    container.id = 'error-notifications';
    container.className = 'error-notifications';
    container.setAttribute('aria-live', 'assertive');
    document.body.append(container);
  }
  const text = String(message);
  const existing = Array.from(container.children).find(item => item.dataset.message === text && !item.classList.contains('leaving'));
  if (existing) {
    existing.refreshTimeout();
    existing.classList.remove('repeat');
    void existing.offsetWidth;
    existing.classList.add('repeat');
    return;
  }
  const previousPositions = new Map(Array.from(container.children, item => [item, item.getBoundingClientRect().top]));
  const item = document.createElement('div');
  item.className = 'error-notification';
  item.dataset.message = text;
  const icon = document.createElement('span');
  icon.className = 'error-notification-icon';
  icon.setAttribute('aria-hidden', 'true');
  icon.textContent = '!';
  const content = document.createElement('div');
  content.className = 'error-notification-content';
  const heading = document.createElement('strong');
  heading.textContent = t('Something needs your attention');
  const description = document.createElement('p');
  description.textContent = text;
  content.append(heading, description);
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'error-notification-close';
  close.setAttribute('aria-label', t('Dismiss notification'));
  close.textContent = '×';
  item.append(icon, content, close);
  container.append(item);
  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    for (const [previous, top] of previousPositions) {
      const offset = top - previous.getBoundingClientRect().top;
      if (offset) previous.animate([{ translate: `0 ${offset}px` }, { translate: '0 0' }],
        { duration: 350, easing: 'cubic-bezier(.16, 1, .3, 1)' });
    }
  }
  const duration = Math.max(10000, text.trim().split(/\s+/).length * 500 + 4000);
  let remaining = duration;
  let started = Date.now();
  let timer;
  let paused = false;
  const dismiss = () => {
    clearTimeout(timer);
    if (item.classList.contains('leaving')) return;
    item.classList.add('leaving');
    setTimeout(() => item.remove(), 250);
  };
  const pause = () => {
    if (paused) return;
    paused = true;
    clearTimeout(timer);
    remaining = Math.max(0, remaining - (Date.now() - started));
  };
  const resume = () => {
    if (!paused || item.classList.contains('leaving') || item.matches(':hover') || item.contains(document.activeElement)) return;
    paused = false;
    started = Date.now();
    timer = setTimeout(dismiss, remaining);
  };
  item.refreshTimeout = () => {
    clearTimeout(timer);
    remaining = duration;
    started = Date.now();
    if (!paused) timer = setTimeout(dismiss, remaining);
  };
  item.addEventListener('mouseenter', pause);
  item.addEventListener('mouseleave', resume);
  item.addEventListener('focusin', pause);
  item.addEventListener('focusout', () => setTimeout(resume, 0));
  close.addEventListener('click', dismiss);
  timer = setTimeout(dismiss, remaining);
}

window.addEventListener('error', event => errorNotification(event.message || t('An unexpected error occurred.')));
window.addEventListener('unhandledrejection', event => errorNotification(event.reason?.message || String(event.reason || t('An unexpected error occurred.'))));

async function setupCourseWindow(chat) {
  const documentId = chat?.documentId;
  if (!documentId) return;
  courseNotifications?.replaceChildren();
  graphCache.delete(documentId);
  courseNotification(t('Course window is ready for {name}.', { name: chat.courseName || chat.title || t('your course') }));
  try {
    let graph = graphCache.get(documentId);
    if (!graph) {
      const response = await fetch('/api/agent/graph', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_id: documentId }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || t('The full graph could not be loaded.'));
      graph = body.graph;
      graphCache.set(documentId, graph);
    }
    if (chat.documentId !== documentId) return;
    courseNotification(t('Full graph list is ready ({count} topics).', { count: graph.topics.length }));
    await preloadRoadmap(chat, true);
    const key = roadmapKey(chat);
    while (roadmapLoads.has(key)) await new Promise(resolve => setTimeout(resolve, 50));
    if (!roadmapCache.has(key)) await preloadRoadmap(chat, true);
    if (chat.documentId !== documentId) return;
    if (!roadmapCache.has(key)) throw new Error(chat.outlineError || t('The roadmap could not be loaded.'));
    courseNotification(t('Roadmap is ready ({count} atoms).', { count: roadmapCache.get(key).atoms.length }));
    if (activeChatId === chat.id) {
      renderLearningStart(); renderCourse(); renderGraphPreview(); renderRoadmapPreview();
      const loaded = roadmapCache.get(key);
      notice.textContent = loaded?.mode === 'knowledge_graph'
        ? (loaded.onboarding?.status === 'complete'
          ? t('Course window is ready. Your goal-based roadmap is built from your onboarding answers.')
          : t('Course window is ready. Answer the onboarding questions to build your goal-based roadmap.'))
        : t('Course window, graph list, and roadmap are ready. Choose whether you know some of this material to begin.');
    }
  } catch (error) {
    if (activeChatId === chat.id && chat.documentId === documentId) {
      errorNotification(t('Course setup could not finish: {message}', { message: error.message }));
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
        sourceUrl: item.sourceUrl, graphLogUrl: item.graphLogUrl, quizReport: item.quizReport })) }));
  } catch (error) { notice.textContent = t('Could not save chat history: {message}', { message: error.message }); errorNotification(notice.textContent); }
}


// Storage status check (moved from the old inline panel script so the labels
// can be translated). The process button waits for window.storageReady.
window.storageReady = false;
window.dbStatusState = { state: 'checking', message: '' };

function renderDbStatus() {
  if (!dbStatus) return;
  const label = document.getElementById('db-status-label') || dbStatus;
  const state = window.dbStatusState;
  if (state.state === 'ok') {
    dbStatus.className = 'db-status ok';
    label.textContent = t('Storage + Neo4j connected');
  } else if (state.state === 'bad') {
    dbStatus.className = 'db-status bad';
    label.textContent = t('Storage not ready: {message}', { message: state.message });
  } else {
    dbStatus.className = 'db-status checking';
    label.textContent = t('Checking storage…');
  }
}

(function checkDatabaseStatus() {
  if (!dbStatus) return;
  renderDbStatus();
  (async () => {
    let timeout;
    try {
      const result = await Promise.race([
        fetch('/api/database-status', { cache: 'no-store' }).then(async response => ({
          response, body: await response.json().catch(() => ({}))
        })),
        new Promise((_, reject) => {
          timeout = setTimeout(() => reject(new Error(t('Storage check timed out after 15 seconds.'))), 15000);
        })
      ]);
      if (!result.response.ok || !result.body.ok) throw new Error(result.body.error || t('Storage check failed.'));
      window.storageReady = true;
      window.dbStatusState = { state: 'ok', message: '' };
    } catch (error) {
      window.dbStatusState = { state: 'bad', message: error.message };
      errorNotification(t('Storage not ready: {message}', { message: error.message }));
    } finally {
      clearTimeout(timeout);
      renderDbStatus();
    }
  })();
})();

document.addEventListener('uilanguagechange', renderDbStatus);
