// Application shell: view routing, collapsible navigation, the contextual
// panel, the dashboard, and the global resource library. This script loads
// last so it can call the rendering functions defined by the earlier modules.

const SHELL_VIEW_IDS = ['dashboard', 'course', 'chat', 'create', 'library', 'graph'];
const SHELL_STORAGE = {
  view: 'lms-active-view',
  sidebar: 'lms-sidebar-collapsed',
  context: 'lms-context-open',
};
const SHELL_VIEW_META = {
  dashboard: { title: 'Home', subtitle: 'Your learning workspace' },
  course: { title: 'My Learning', subtitle: 'Focused course workspace' },
  chat: { title: 'AI Assistant', subtitle: 'Ask questions about your documents' },
  create: { title: 'Create course', subtitle: 'Turn a PDF into a structured course' },
  library: { title: 'Library', subtitle: 'Documents, reading paths, and generated resources' },
  graph: { title: 'Knowledge Graphs', subtitle: 'Explore topics and prerequisites' },
};

const shellState = {
  view: 'dashboard',
  sidebarCollapsed: false,
  contextOpen: true,
  mobileContextOpen: false,
  libraryFilter: 'all',
  initialized: false,
};

function shellT(key, vars) {
  return typeof window.t === 'function' ? window.t(key, vars) : key;
}

function shellEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function shellIcon(paths, viewBox = '0 0 20 20') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('viewBox', viewBox);
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.6');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('aria-hidden', 'true');
  for (const d of paths) {
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', d);
    svg.append(path);
  }
  return svg;
}

function shellReadStorage(key, fallback) {
  try {
    const value = localStorage.getItem(key);
    return value == null ? fallback : value;
  } catch (error) { return fallback; }
}

function shellWriteStorage(key, value) {
  try { localStorage.setItem(key, value); } catch (error) { /* ignore */ }
}

function shellIsMobile() {
  if (typeof window.matchMedia === 'function') {
    try { return window.matchMedia('(max-width: 1024px)').matches; } catch (error) { /* ignore */ }
  }
  return typeof window.innerWidth === 'number' && window.innerWidth <= 1024;
}

function shellActiveChat() {
  return typeof activeChat === 'function' ? activeChat() : null;
}

function shellAllChats() {
  return typeof chats !== 'undefined' && Array.isArray(chats) ? chats : [];
}

function shellAllDocs() {
  return typeof savedDocs !== 'undefined' && Array.isArray(savedDocs) ? savedDocs : [];
}

function shellAllUploads() {
  return typeof uploads !== 'undefined' && Array.isArray(uploads) ? uploads : [];
}

function shellRoadmapFor(chat) {
  if (!chat?.documentId) return null;
  if (typeof roadmap !== 'undefined' && roadmap && roadmap.document_id === chat.documentId
    && typeof activeChatId !== 'undefined' && activeChatId === chat.id) {
    return roadmap;
  }
  if (typeof roadmapCache !== 'undefined' && typeof roadmapKey === 'function') {
    return roadmapCache.get(roadmapKey(chat)) || null;
  }
  return null;
}

function shellProgressFor(chat) {
  const data = shellRoadmapFor(chat);
  if (!data || !Array.isArray(data.atoms) || !data.atoms.length) return null;
  const total = data.atoms.length;
  const done = data.atoms.filter(atom => atom.status === 'complete').length;
  const chapters = Array.isArray(data.chapters) ? data.chapters : [];
  const chaptersDone = chapters.filter(chapter => chapter.quiz_complete || chapter.complete).length;
  return {
    done,
    total,
    percent: Math.round((done / total) * 100),
    chapters: chapters.length,
    chaptersDone,
    mode: data.mode || chat.courseMode || 'knowledge_graph',
  };
}

function shellModeLabel(mode) {
  return shellT(mode === 'linear' ? 'Linear reading path' : 'Knowledge graph');
}

function shellCourseEntries() {
  const entries = [];
  const seenDocs = new Set();
  for (const chat of shellAllChats()) {
    if (!chat.documentId || seenDocs.has(chat.documentId)) continue;
    const doc = shellAllDocs().find(item => item.id === chat.documentId) || null;
    const title = chat.courseName || doc?.name || chat.title || shellT('Course');
    entries.push({
      chatId: chat.id,
      docId: chat.documentId,
      title,
      mode: chat.courseMode || doc?.mode || 'knowledge_graph',
      chat,
      doc,
      progress: shellProgressFor(chat),
    });
    seenDocs.add(chat.documentId);
  }
  for (const doc of shellAllDocs()) {
    if (seenDocs.has(doc.id)) continue;
    entries.push({
      chatId: null,
      docId: doc.id,
      title: doc.name || shellT('Course'),
      mode: doc.mode || 'knowledge_graph',
      chat: null,
      doc,
      progress: null,
    });
    seenDocs.add(doc.id);
  }
  return entries;
}

function shellInitial(title) {
  const value = String(title || '').trim();
  return value ? value.charAt(0).toUpperCase() : 'C';
}

function shellProgressBar(percent) {
  const track = shellEl('div', 'progress-track');
  track.setAttribute('role', 'progressbar');
  track.setAttribute('aria-valuemin', '0');
  track.setAttribute('aria-valuemax', '100');
  track.setAttribute('aria-valuenow', String(percent));
  const fill = shellEl('div', 'progress-fill');
  fill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  track.append(fill);
  return track;
}

function shellEmptyState(title, description, actionLabel, action) {
  const box = shellEl('div', 'shell-empty');
  box.append(shellEl('strong', '', title), shellEl('p', '', description));
  if (actionLabel && action) {
    const button = shellEl('button', 'btn primary', actionLabel);
    button.type = 'button';
    button.addEventListener('click', action);
    box.append(button);
  }
  return box;
}

/* ── Navigation ─────────────────────────────────────────────────────────── */

function shellParseHashView() {
  const raw = String(window.location.hash || '').replace(/^#\/?/, '').split(/[/?]/)[0];
  return SHELL_VIEW_IDS.includes(raw) ? raw : null;
}

function shellUpdateNav(view) {
  for (const button of document.querySelectorAll('.nav-item[data-view]')) {
    const active = button.dataset.view === view;
    button.classList.toggle('active', active);
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  const workspaceNav = document.getElementById('workspace-navigation');
  if (workspaceNav) workspaceNav.hidden = !['course', 'chat', 'graph', 'library'].includes(view);
  for (const [id, target] of Object.entries({ 'help-toggle': 'chat', 'roadmap-toggle': 'course', 'graph-toggle': 'graph', 'files-toggle': 'library' })) {
    const button = document.getElementById(id);
    if (!button) continue;
    const active = view === target;
    button.classList.toggle('primary', active);
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
}

function shellUpdateHeading(view) {
  const meta = SHELL_VIEW_META[view] || SHELL_VIEW_META.dashboard;
  const title = document.getElementById('view-title');
  const subtitle = document.getElementById('view-subtitle');
  if (title) title.textContent = shellT(meta.title);
  if (subtitle) subtitle.textContent = shellT(meta.subtitle);
}

function shellSetView(view, options = {}) {
  const next = SHELL_VIEW_IDS.includes(view) ? view : 'dashboard';
  shellState.view = next;
  shellWriteStorage(SHELL_STORAGE.view, next);
  if (!options.fromHash) {
    try { window.history.replaceState(null, '', `#/${next}`); } catch (error) { /* ignore */ }
  }
  for (const section of document.querySelectorAll('.app-view')) {
    section.hidden = section.dataset.view !== next;
  }
  shellUpdateNav(next);
  shellUpdateHeading(next);
  if (next === 'dashboard') shellRenderDashboard();
  else if (next === 'course') {
    shellSyncCourseView();
    if (typeof renderRoadmapPreview === 'function') renderRoadmapPreview();
  } else if (next === 'chat') {
    if (typeof renderAgentMessages === 'function') renderAgentMessages();
    shellRenderChatContext();
  } else if (next === 'library') {
    if (typeof renderFiles === 'function') renderFiles();
    shellApplyLibraryFilter();
  } else if (next === 'graph') {
    shellSyncGraphDocument();
    if (shellActiveChat()?.documentId && typeof loadGraph === 'function') loadGraph(true);
    else if (typeof renderGraphPreview === 'function') renderGraphPreview();
    shellRenderGraphContext();
  } else if (next === 'create') {
    if (typeof updateProcessButton === 'function') updateProcessButton();
  }
  if (shellIsMobile()) shellState.mobileContextOpen = false;
  shellUpdateContextPanel();
  shellCloseSidebar();
  if (options.focus) {
    const target = document.getElementById(options.focus);
    if (target && typeof target.focus === 'function') target.focus();
  }
}

function shellOpenMyLearning() {
  const active = shellActiveChat();
  if (active?.documentId) {
    shellSetView('course');
    return;
  }
  const entries = shellCourseEntries();
  if (entries.length) {
    shellOpenCourseForDocument(entries[0].docId, entries[0].chatId);
    return;
  }
  shellSetView('course');
}

function shellOpenCourseForDocument(docId, chatId) {
  shellHideCreationResult();
  let chat = chatId
    ? shellAllChats().find(item => item.id === chatId)
    : shellAllChats().find(item => item.documentId === docId);
  if (!chat && docId) {
    const doc = shellAllDocs().find(item => item.id === docId);
    if (typeof createChat === 'function') {
      chat = createChat(doc?.name || shellT('Course'), docId);
      chat.courseMode = doc?.mode || 'knowledge_graph';
      chat.courseName = doc?.name || '';
      if (typeof saveWorkspace === 'function') saveWorkspace();
      if (typeof renderChats === 'function') renderChats();
      if (typeof renderDocumentOptions === 'function') renderDocumentOptions();
      if (typeof renderAgentMessages === 'function') renderAgentMessages();
      if (typeof renderCourse === 'function') renderCourse();
      if (typeof renderFiles === 'function') renderFiles();
    }
  }
  if (chat && typeof activateChat === 'function') activateChat(chat.id);
  shellSetView('course');
}

function shellOpenChat() {
  if (!shellActiveChat() && typeof createChat === 'function') {
    createChat(shellT('New chat'));
    if (typeof renderChats === 'function') renderChats();
    if (typeof renderAgentMessages === 'function') renderAgentMessages();
  }
  shellSetView('chat', { focus: 'agent-input' });
}

function shellOpenCreate() {
  shellSetView('create');
}

function shellOpenLibrary() {
  shellSetView('library');
}

function shellOpenGraph() {
  shellSetView('graph');
}

/* ── Sidebar ────────────────────────────────────────────────────────────── */

function shellApplySidebarState() {
  const shell = document.getElementById('app-shell');
  if (!shell) return;
  shell.classList.toggle('sidebar-collapsed', shellState.sidebarCollapsed);
  const collapse = document.getElementById('sidebar-collapse');
  if (collapse) {
    collapse.setAttribute('aria-expanded', String(!shellState.sidebarCollapsed));
    collapse.setAttribute('aria-label', shellT(shellState.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'));
    collapse.setAttribute('title', shellT(shellState.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'));
  }
}

function shellToggleSidebar() {
  shellState.sidebarCollapsed = !shellState.sidebarCollapsed;
  shellWriteStorage(SHELL_STORAGE.sidebar, shellState.sidebarCollapsed ? '1' : '0');
  shellApplySidebarState();
}

function shellOpenSidebar() {
  const shell = document.getElementById('app-shell');
  const backdrop = document.getElementById('sidebar-backdrop');
  if (!shell) return;
  shell.classList.add('sidebar-open');
  if (backdrop) backdrop.hidden = false;
  const toggle = document.getElementById('mobile-menu-toggle');
  if (toggle) toggle.setAttribute('aria-expanded', 'true');
}

function shellCloseSidebar() {
  const shell = document.getElementById('app-shell');
  const backdrop = document.getElementById('sidebar-backdrop');
  if (!shell) return;
  shell.classList.remove('sidebar-open');
  if (backdrop) backdrop.hidden = true;
  const toggle = document.getElementById('mobile-menu-toggle');
  if (toggle) toggle.setAttribute('aria-expanded', 'false');
}

/* ── Course list in the sidebar ─────────────────────────────────────────── */

function shellRenderCourseList() {
  const list = document.getElementById('course-list');
  if (!list) return;
  list.replaceChildren();
  const entries = shellCourseEntries();
  if (!entries.length) {
    const empty = shellEl('div', 'sidebar-empty', shellT('No courses yet'));
    list.append(empty);
    return;
  }
  for (const entry of entries) {
    const row = shellEl('div', 'course-item');
    const button = shellEl('button', 'course-item-open');
    button.type = 'button';
    const active = entry.chatId && entry.chatId === (typeof activeChatId !== 'undefined' ? activeChatId : '');
    row.classList.toggle('active', Boolean(active));
    if (active) button.setAttribute('aria-current', 'true');
    const icon = shellEl('span', 'course-item-icon', shellInitial(entry.title));
    icon.setAttribute('aria-hidden', 'true');
    const body = shellEl('span', 'course-item-body');
    const title = shellEl('span', 'course-item-title', entry.title);
    const meta = shellEl('span', 'course-item-meta', shellModeLabel(entry.mode));
    body.append(title, meta);
    if (entry.progress) {
      const progress = shellEl('span', 'course-item-progress');
      progress.append(shellProgressBar(entry.progress.percent));
      const label = shellEl('span', 'course-item-progress-label',
        shellT('{done}/{total} atoms', { done: entry.progress.done, total: entry.progress.total }));
      progress.append(label);
      body.append(progress);
    }
    button.append(icon, body);
    button.addEventListener('click', () => shellOpenCourseForDocument(entry.docId, entry.chatId));
    const remove = shellEl('button', 'course-item-delete', shellT('Delete'));
    remove.type = 'button';
    const label = shellT('Delete course: {title}', { title: entry.title });
    remove.setAttribute('aria-label', label);
    remove.title = label;
    remove.addEventListener('click', () => shellDeleteCourse(entry, remove));
    row.append(button, remove);
    list.append(row);
  }
}

async function shellDeleteCourse(entry, button) {
  const relatedChats = shellAllChats().filter(chat => chat.documentId === entry.docId);
  const chatIds = new Set(relatedChats.map(chat => chat.id));
  const relatedUploads = shellAllUploads().filter(item => item.result?.documentId === entry.docId || chatIds.has(item.chatId));
  if (relatedChats.some(chat => pendingChats.has(chat.id)) ||
      (chatIds.has(activeChatId) && courseBusy) || relatedUploads.some(item => item.state === 'Processing')) {
    errorNotification(shellT('Wait for this course’s current activity to finish before deleting it.'));
    return;
  }
  if (!window.confirm(shellT('Permanently delete this course and all its chats, files, graph, and progress? This cannot be undone.'))) return;
  button.disabled = true;
  try {
    for (const item of relatedUploads) {
      await deleteStoredFile(`${item.id}:source`);
      await deleteStoredFile(`${item.id}:result`);
    }
    const ids = [...new Set([...chatIds, ...relatedUploads.map(item => item.id)])];
    const response = await fetch('/api/course', {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ document_id: entry.docId, file_ids: ids }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || shellT('Could not delete course.'));
    const wasActive = chatIds.has(activeChatId);
    chats = chats.filter(chat => !chatIds.has(chat.id));
    savedDocs = savedDocs.filter(doc => doc.id !== entry.docId);
    uploads = uploads.filter(item => !relatedUploads.includes(item));
    roadmapCache.clear();
    graphCache.clear();
    if (wasActive) {
      activeChatId = '';
      if (chats.length) activateChat(chats[0].id, true);
      else createChat('New chat');
    } else {
      saveWorkspace();
      renderChats();
      renderFiles();
      shellOnActiveChatChanged();
    }
    renderDocumentOptions();
    shellRenderCourseList();
    if (shellState.view === 'dashboard') shellRenderDashboard();
  } catch (error) {
    button.disabled = false;
    errorNotification(shellT('Could not delete course: {message}', { message: error.message }));
  }
}

/* ── Context panel ──────────────────────────────────────────────────────── */

function shellContextTitle(view) {
  if (view === 'chat') return shellT('Document context');
  if (view === 'graph') return shellT('Graph context');
  return shellT('Course outline');
}

function shellRenderContextProgress(chat, progress) {
  const host = document.getElementById('context-progress');
  if (!host) return;
  host.replaceChildren();
  if (!chat?.documentId) {
    host.append(shellEl('p', 'context-caption', shellT('No document selected')));
    return;
  }
  const heading = shellEl('div', 'context-block-head');
  heading.append(shellEl('h3', '', shellT('Course progress')));
  host.append(heading);
  if (!progress) {
    host.append(shellEl('p', 'context-caption', shellT('Progress appears when a course outline loads.')));
    return;
  }
  const row = shellEl('div', 'context-progress-row');
  row.append(shellEl('strong', '', `${progress.percent}%`));
  row.append(shellEl('span', '', shellT('{done}/{total} atoms', { done: progress.done, total: progress.total })));
  host.append(row, shellProgressBar(progress.percent));
  if (progress.chapters) {
    host.append(shellEl('p', 'context-caption',
      shellT('{done}/{total} chapters complete', { done: progress.chaptersDone, total: progress.chapters })));
  }
}

function shellRenderContextSources(chat, doc) {
  const host = document.getElementById('context-sources');
  if (!host) return;
  host.replaceChildren();
  if (!chat?.documentId) {
    host.append(shellEl('p', 'context-caption', shellT('No document selected')));
    return;
  }
  const upload = shellAllUploads().find(item => item.chatId === chat.id || item.result?.documentId === chat.documentId);
  const sources = [];
  if (doc) sources.push({ name: doc.name || shellT('Document'), meta: shellModeLabel(doc.mode || chat.courseMode), url: doc.sourceUrl || upload?.sourceUrl });
  if (upload && !sources.some(item => item.name === upload.file?.name)) {
    sources.push({ name: upload.file?.name || shellT('Document'), meta: shellT('Source PDF'), url: upload.sourceUrl });
  }
  if (!sources.length) {
    host.append(shellEl('p', 'context-caption', shellT('No source documents are available for this course.')));
    return;
  }
  for (const source of sources) {
    const row = shellEl('div', 'context-source');
    const info = shellEl('div', 'context-source-info');
    info.append(shellEl('strong', '', source.name), shellEl('span', '', source.meta));
    row.append(info);
    if (source.url) {
      const link = shellEl('a', 'download', shellT('Download'));
      link.href = source.url;
      link.download = source.name;
      row.append(link);
    }
    host.append(row);
  }
  const libraryButton = shellEl('button', 'text-button', shellT('Open library'));
  libraryButton.type = 'button';
  libraryButton.addEventListener('click', shellOpenLibrary);
  host.append(libraryButton);
}

function shellRenderChatContext() {
  const host = document.getElementById('context-chat-content');
  if (!host) return;
  host.replaceChildren();
  const chat = shellActiveChat();
  if (!chat) {
    host.append(shellEl('p', 'context-caption', shellT('Start a conversation to see its context.')));
    return;
  }
  const doc = shellAllDocs().find(item => item.id === chat.documentId);
  const heading = shellEl('div', 'context-block-head');
  heading.append(shellEl('h3', '', shellT('Selected document')));
  host.append(heading);
  if (doc || chat.documentId) {
    host.append(shellEl('strong', 'context-value', doc?.name || chat.courseName || shellT('Document')));
    host.append(shellEl('p', 'context-caption', shellModeLabel(chat.courseMode || doc?.mode || 'knowledge_graph')));
  } else {
    host.append(shellEl('p', 'context-caption', shellT('No document selected')));
  }
  const messages = Array.isArray(chat.messages) ? chat.messages.length : 0;
  host.append(shellEl('p', 'context-caption', shellT('{count} messages', { count: messages })));
  const actions = shellEl('div', 'context-actions');
  if (chat.documentId) {
    const openCourse = shellEl('button', 'btn', shellT('Open course workspace'));
    openCourse.type = 'button';
    openCourse.addEventListener('click', () => shellSetView('course'));
    actions.append(openCourse);
  }
  const openLibrary = shellEl('button', 'btn', shellT('Open library'));
  openLibrary.type = 'button';
  openLibrary.addEventListener('click', shellOpenLibrary);
  actions.append(openLibrary);
  host.append(actions);
}

function shellRenderGraphContext() {
  const host = document.getElementById('context-graph-content');
  if (!host) return;
  host.replaceChildren();
  const chat = shellActiveChat();
  const doc = shellAllDocs().find(item => item.id === chat?.documentId);
  const heading = shellEl('div', 'context-block-head');
  heading.append(shellEl('h3', '', shellT('Selected document')));
  host.append(heading);
  if (!chat?.documentId) {
    host.append(shellEl('p', 'context-caption', shellT('No document selected')));
    return;
  }
  host.append(shellEl('strong', 'context-value', doc?.name || chat.courseName || shellT('Document')));
  host.append(shellEl('p', 'context-caption', shellModeLabel(chat.courseMode || doc?.mode || 'knowledge_graph')));
  const roadmapData = shellRoadmapFor(chat);
  const topics = roadmapData?.atoms?.length || chat.outline?.topics?.length;
  if (topics) host.append(shellEl('p', 'context-caption', shellT('{count} topics', { count: topics })));
  const openCourse = shellEl('button', 'btn', shellT('Open course workspace'));
  openCourse.type = 'button';
  openCourse.addEventListener('click', () => shellSetView('course'));
  host.append(openCourse);
}

function shellUpdateContextPanel() {
  const panel = document.getElementById('context-panel');
  const toggle = document.getElementById('context-toggle');
  const backdrop = document.getElementById('context-backdrop');
  if (!panel) return;
  const view = shellState.view;
  const showable = view === 'course' || view === 'chat' || view === 'graph';
  if (toggle) toggle.hidden = !showable;
  if (!showable) {
    const outline = document.getElementById('roadmap-toggle');
    if (outline) outline.setAttribute('aria-expanded', 'false');
    panel.hidden = true;
    if (backdrop) backdrop.hidden = true;
    return;
  }
  const open = shellIsMobile()
    ? Boolean(shellState.mobileContextOpen)
    : Boolean(shellState.contextOpen);
  panel.hidden = !open;
  const outline = document.getElementById('roadmap-toggle');
  if (outline) outline.setAttribute('aria-expanded', String(view === 'course' && open));
  if (toggle) toggle.setAttribute('aria-expanded', String(open));
  if (backdrop) backdrop.hidden = !(open && shellIsMobile());
  const title = document.getElementById('context-title');
  if (title) title.textContent = shellContextTitle(view);
  const sections = {
    course: document.getElementById('context-course'),
    chat: document.getElementById('context-chat'),
    graph: document.getElementById('context-graph'),
  };
  for (const [name, section] of Object.entries(sections)) {
    if (section) section.hidden = name !== view;
  }
  if (view === 'course') {
    const chat = shellActiveChat();
    const progress = chat ? shellProgressFor(chat) : null;
    shellRenderContextProgress(chat, progress);
    shellRenderContextSources(chat, shellAllDocs().find(item => item.id === chat?.documentId));
    if (typeof renderRoadmap === 'function' && typeof roadmap !== 'undefined' && roadmap) renderRoadmap();
    else if (typeof renderRoadmapPreview === 'function') renderRoadmapPreview();
  } else if (view === 'chat') {
    shellRenderChatContext();
  } else if (view === 'graph') {
    shellRenderGraphContext();
  }
}

function shellToggleContext() {
  const view = shellState.view;
  if (!(view === 'course' || view === 'chat' || view === 'graph')) return;
  if (shellIsMobile()) {
    shellState.mobileContextOpen = !shellState.mobileContextOpen;
  } else {
    shellState.contextOpen = !shellState.contextOpen;
    shellWriteStorage(SHELL_STORAGE.context, shellState.contextOpen ? '1' : '0');
  }
  shellUpdateContextPanel();
}

function shellOpenOutline() {
  if (shellState.view !== 'course') shellOpenMyLearning();
  if (shellIsMobile()) shellState.mobileContextOpen = true;
  else {
    shellState.contextOpen = true;
    shellWriteStorage(SHELL_STORAGE.context, '1');
  }
  shellUpdateContextPanel();
}

function shellCloseContext() {
  shellState.mobileContextOpen = false;
  if (!shellIsMobile()) {
    shellState.contextOpen = false;
    shellWriteStorage(SHELL_STORAGE.context, '0');
  }
  shellUpdateContextPanel();
}

function shellAfterAtomNavigate() {
  if (shellIsMobile()) shellCloseContext();
}

/* ── Dashboard ──────────────────────────────────────────────────────────── */

function shellRenderContinue(entries) {
  const host = document.getElementById('dashboard-continue');
  if (!host) return;
  host.replaceChildren();
  const activeId = typeof activeChatId !== 'undefined' ? activeChatId : '';
  const entry = entries.find(item => item.chatId && item.chatId === activeId) || entries[0];
  if (!entry) {
    host.append(shellEmptyState(
      shellT('Create your first course'),
      shellT('Upload a PDF or import an existing graph to start learning.'),
      shellT('Create course'),
      shellOpenCreate,
    ));
    return;
  }
  const card = shellEl('div', 'continue-card');
  const icon = shellEl('div', 'course-item-icon large', shellInitial(entry.title));
  icon.setAttribute('aria-hidden', 'true');
  const body = shellEl('div', 'continue-card-body');
  body.append(shellEl('strong', 'continue-card-title', entry.title));
  body.append(shellEl('span', 'continue-card-meta', shellModeLabel(entry.mode)));
  if (entry.progress) {
    const progress = shellEl('div', 'continue-card-progress');
    progress.append(shellProgressBar(entry.progress.percent));
    progress.append(shellEl('span', '', shellT('{done}/{total} atoms', { done: entry.progress.done, total: entry.progress.total })));
    body.append(progress);
  }
  const action = shellEl('button', 'btn primary', shellT('Continue'));
  action.type = 'button';
  action.addEventListener('click', () => shellOpenCourseForDocument(entry.docId, entry.chatId));
  card.append(icon, body, action);
  host.append(card);
}

function shellRenderRecentCourses(entries) {
  const host = document.getElementById('dashboard-courses');
  if (!host) return;
  host.replaceChildren();
  if (!entries.length) {
    host.append(shellEmptyState(
      shellT('No courses yet'),
      shellT('Your courses will appear here after you build one from a PDF.'),
      shellT('Create course'),
      shellOpenCreate,
    ));
    return;
  }
  for (const entry of entries.slice(0, 6)) {
    const card = shellEl('article', 'course-tile');
    const top = shellEl('div', 'course-tile-top');
    const icon = shellEl('span', 'course-item-icon', shellInitial(entry.title));
    icon.setAttribute('aria-hidden', 'true');
    top.append(icon, shellEl('span', 'course-tile-mode', shellModeLabel(entry.mode)));
    const title = shellEl('h4', 'course-tile-title', entry.title);
    card.append(top, title);
    if (entry.progress) {
      const progress = shellEl('div', 'course-tile-progress');
      progress.append(shellProgressBar(entry.progress.percent));
      progress.append(shellEl('span', '', shellT('{done}/{total} atoms', { done: entry.progress.done, total: entry.progress.total })));
      card.append(progress);
    } else {
      card.append(shellEl('p', 'course-tile-note', shellT('Open to load progress.')));
    }
    const open = shellEl('button', 'btn', shellT('Open course'));
    open.type = 'button';
    open.addEventListener('click', () => shellOpenCourseForDocument(entry.docId, entry.chatId));
    card.append(open);
    host.append(card);
  }
}

function shellRenderProgress(entries) {
  const host = document.getElementById('dashboard-progress');
  if (!host) return;
  host.replaceChildren();
  const withProgress = entries.filter(entry => entry.progress);
  if (!withProgress.length) {
    host.append(shellEl('p', 'shell-note', shellT('Progress appears when a course outline loads.')));
    return;
  }
  for (const entry of withProgress.slice(0, 5)) {
    const row = shellEl('div', 'progress-row');
    const top = shellEl('div', 'progress-row-head');
    top.append(shellEl('strong', '', entry.title), shellEl('span', '', `${entry.progress.percent}%`));
    row.append(top, shellProgressBar(entry.progress.percent));
    row.append(shellEl('span', 'progress-row-meta',
      shellT('{done}/{total} atoms', { done: entry.progress.done, total: entry.progress.total })));
    host.append(row);
  }
}

function shellRenderActivity() {
  const host = document.getElementById('dashboard-activity');
  if (!host) return;
  host.replaceChildren();
  const recent = shellAllChats().slice(0, 5);
  if (!recent.length) {
    host.append(shellEmptyState(
      shellT('No recent activity'),
      shellT('Start a conversation with the assistant about your documents.'),
      shellT('Start a conversation'),
      shellOpenChat,
    ));
    return;
  }
  for (const chat of recent) {
    const button = shellEl('button', 'activity-item');
    button.type = 'button';
    const title = shellEl('strong', '', chat.title || shellT('New chat'));
    const messages = Array.isArray(chat.messages) ? chat.messages : [];
    const last = messages[messages.length - 1];
    const snippet = last ? String(last.content || '').replace(/\s+/g, ' ').slice(0, 90) : shellT('No messages yet');
    const meta = shellEl('span', '', shellT('{count} messages', { count: messages.length }));
    button.append(title, shellEl('p', '', snippet), meta);
    button.addEventListener('click', () => {
      if (typeof activateChat === 'function') activateChat(chat.id);
      shellSetView('chat');
    });
    host.append(button);
  }
}

function shellRenderLibrarySummary() {
  const host = document.getElementById('dashboard-library');
  if (!host) return;
  host.replaceChildren();
  const uploads = shellAllUploads();
  const docs = shellAllDocs();
  const reports = shellAllChats().filter(chat => chat.finalQuizReport).length
    + uploads.filter(item => item.quizReport).length;
  const rows = [
    [shellT('Uploaded PDFs'), uploads.filter(item => !item.sourceDeleted && item.file?.name?.toLowerCase().endsWith('.pdf')).length],
    [shellT('Processed courses'), docs.length],
    [shellT('Generated resources'), reports],
  ];
  for (const [label, value] of rows) {
    const row = shellEl('div', 'library-stat');
    row.append(shellEl('span', '', label), shellEl('strong', '', String(value)));
    host.append(row);
  }
  const button = shellEl('button', 'btn', shellT('Open library'));
  button.type = 'button';
  button.addEventListener('click', shellOpenLibrary);
  host.append(button);
}

function shellRenderDashboard() {
  const entries = shellCourseEntries();
  shellRenderContinue(entries);
  shellRenderRecentCourses(entries);
  shellRenderProgress(entries);
  shellRenderActivity();
  shellRenderLibrarySummary();
}

/* ── Course workspace header ────────────────────────────────────────────── */

function shellSyncCourseView() {
  const empty = document.getElementById('course-empty');
  const content = document.getElementById('course-content');
  const chat = shellActiveChat();
  const hasCourse = Boolean(chat?.documentId);
  if (empty) empty.hidden = hasCourse;
  if (content) content.hidden = !hasCourse;
  if (!hasCourse) return;
  const doc = shellAllDocs().find(item => item.id === chat.documentId);
  const title = chat.courseName || doc?.name || chat.title || shellT('Course');
  const titleNode = document.getElementById('course-title');
  if (titleNode) titleNode.textContent = title;
  const mode = chat.courseMode || doc?.mode || 'knowledge_graph';
  const roadmapData = shellRoadmapFor(chat);
  const atomCount = roadmapData?.atoms?.length || chat.outline?.topics?.length || null;
  const contextNode = document.getElementById('course-context');
  if (contextNode) {
    const parts = [shellModeLabel(mode)];
    if (atomCount) parts.push(shellT('{count} atoms', { count: atomCount }));
    contextNode.textContent = parts.join(' · ');
  }
  const strip = document.getElementById('course-progress-strip');
  if (strip) {
    const progress = shellProgressFor(chat);
    strip.replaceChildren();
    if (!progress) {
      strip.hidden = true;
    } else {
      strip.hidden = false;
      const head = shellEl('div', 'course-progress-head');
      head.append(shellEl('strong', '', shellT('Course progress')));
      head.append(shellEl('span', '', shellT('{done}/{total} atoms', { done: progress.done, total: progress.total })));
      strip.append(head, shellProgressBar(progress.percent));
    }
  }
  const chatOpenCourse = document.getElementById('chat-open-course');
  if (chatOpenCourse) chatOpenCourse.disabled = !chat.documentId;
}

function shellSyncGraphDocument() {
  const select = document.getElementById('graph-document');
  if (!select) return;
  const chat = shellActiveChat();
  const current = chat?.documentId || '';
  if (select.options.length <= 1 && typeof renderDocumentOptions === 'function') renderDocumentOptions();
  select.value = current;
}

/* ── Library filters and chat search ────────────────────────────────────── */

function shellApplyChatSearch() {
  const input = document.getElementById('chat-search');
  const list = document.getElementById('chat-list');
  if (!input || !list) return;
  const query = input.value.trim().toLowerCase();
  let visible = 0;
  for (const item of list.querySelectorAll('.chat-item')) {
    const title = String(item.dataset.title || item.textContent || '').toLowerCase();
    const match = !query || title.includes(query);
    item.hidden = !match;
    if (match) visible += 1;
  }
  let empty = document.getElementById('chat-search-empty');
  if (!empty) {
    empty = shellEl('div', 'sidebar-empty');
    empty.id = 'chat-search-empty';
    list.after(empty);
  }
  empty.textContent = shellT('No conversations match your search.');
  empty.hidden = !query || visible > 0;
  if (!query) empty.hidden = true;
}

function shellApplyLibraryFilter() {
  const list = document.getElementById('file-list');
  if (!list) return;
  const input = document.getElementById('library-search');
  const query = input ? input.value.trim().toLowerCase() : '';
  const filter = shellState.libraryFilter;
  let visible = 0;
  for (const item of list.querySelectorAll('.library-item')) {
    const category = item.dataset.category || '';
    const haystack = String(item.dataset.search || '').toLowerCase();
    const match = (filter === 'all' || category === filter) && (!query || haystack.includes(query));
    item.hidden = !match;
    if (match) visible += 1;
  }
  for (const group of list.querySelectorAll('.library-group')) {
    const items = Array.from(group.querySelectorAll('.library-item'));
    group.hidden = items.length > 0 && items.every(item => item.hidden);
  }
  let empty = document.getElementById('library-filter-empty');
  if (!empty) {
    empty = shellEl('div', 'empty-state');
    empty.id = 'library-filter-empty';
    empty.textContent = shellT('No resources match your search.');
    list.append(empty);
  }
  empty.hidden = visible > 0 || !list.querySelector('.library-item');
}

/* ── Creation result ────────────────────────────────────────────────────── */

function shellHideCreationResult() {
  const host = document.getElementById('creation-result');
  if (!host) return;
  host.hidden = true;
  host.replaceChildren();
}

function shellOnCourseCreated(chat) {
  const host = document.getElementById('creation-result');
  if (!host || !chat) return;
  shellRenderCourseList();
  shellSyncCourseView();
  if (shellState.view === 'dashboard') shellRenderDashboard();
  host.replaceChildren();
  host.hidden = false;
  const doc = shellAllDocs().find(item => item.id === chat.documentId);
  const title = chat.courseName || doc?.name || chat.title || shellT('Course');
  const card = shellEl('div', 'creation-result-card');
  card.append(shellEl('div', 'eyebrow', shellT('Course created')));
  card.append(shellEl('h3', '', title));
  card.append(shellEl('p', '', shellT('Your course is ready. Open the workspace to start learning, or find its files in the library.')));
  const actions = shellEl('div', 'creation-result-actions');
  const open = shellEl('button', 'btn primary', shellT('Open course'));
  open.type = 'button';
  open.addEventListener('click', () => shellOpenCourseForDocument(chat.documentId, chat.id));
  const library = shellEl('button', 'btn', shellT('View in library'));
  library.type = 'button';
  library.addEventListener('click', shellOpenLibrary);
  actions.append(open, library);
  card.append(actions);
  host.append(card);
}

/* ── Settings dialog ────────────────────────────────────────────────────── */

function shellCloseSettings() {
  const overlay = document.getElementById('shell-settings-overlay');
  if (overlay) overlay.remove();
}

function shellOpenSettings() {
  shellCloseSettings();
  const overlay = shellEl('div', 'settings-overlay');
  overlay.id = 'shell-settings-overlay';
  const panel = shellEl('div', 'settings-panel');
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-modal', 'true');
  panel.setAttribute('aria-labelledby', 'shell-settings-title');
  const head = shellEl('div', 'settings-head');
  const heading = shellEl('h2', '', shellT('Settings'));
  heading.id = 'shell-settings-title';
  const close = shellEl('button', 'icon-button', '×');
  close.type = 'button';
  close.setAttribute('aria-label', shellT('Close'));
  close.addEventListener('click', shellCloseSettings);
  head.append(heading, close);
  panel.append(head);

  const appearance = shellEl('div', 'settings-group');
  appearance.append(shellEl('h3', '', shellT('Appearance')));
  const themeRow = shellEl('div', 'settings-options');
  for (const [value, label] of [['light', shellT('Light')], ['dark', shellT('Dark')]]) {
    const button = shellEl('button', 'btn', label);
    button.type = 'button';
    button.classList.toggle('primary', (window.uiTheme || 'light') === value);
    button.addEventListener('click', () => {
      if (typeof window.setUITheme === 'function') window.setUITheme(value);
      shellOpenSettings();
    });
    themeRow.append(button);
  }
  appearance.append(themeRow);
  panel.append(appearance);

  const language = shellEl('div', 'settings-group');
  language.append(shellEl('h3', '', shellT('Language')));
  const languageRow = shellEl('div', 'settings-options');
  for (const [value, label] of [['en', shellT('English')], ['fa', shellT('Persian')]]) {
    const button = shellEl('button', 'btn', label);
    button.type = 'button';
    button.classList.toggle('primary', (window.uiLanguage || 'en') === value);
    button.addEventListener('click', () => {
      if (typeof window.setUILanguage === 'function') window.setUILanguage(value);
      shellOpenSettings();
    });
    languageRow.append(button);
  }
  language.append(languageRow);
  panel.append(language);

  const note = shellEl('p', 'shell-note', shellT('Theme, language, chats, and course progress are saved in this browser.'));
  panel.append(note);
  overlay.append(panel);
  overlay.addEventListener('click', event => { if (event.target === overlay) shellCloseSettings(); });
  document.body.append(overlay);
  const first = panel.querySelector('button');
  if (first) first.focus();
}

/* ── Lifecycle hooks ────────────────────────────────────────────────────── */

function shellOnActiveChatChanged() {
  shellRenderCourseList();
  shellSyncCourseView();
  if (shellState.view === 'dashboard') shellRenderDashboard();
  if (shellState.view === 'chat') shellRenderChatContext();
  if (shellState.view === 'graph') {
    shellSyncGraphDocument();
    if (shellActiveChat()?.documentId && typeof loadGraph === 'function') loadGraph(false);
    else if (typeof renderGraphPreview === 'function') renderGraphPreview();
    shellRenderGraphContext();
  }
  shellUpdateContextPanel();
}

function shellRefreshCourseChrome() {
  shellRenderCourseList();
  shellSyncCourseView();
  if (shellState.view === 'course') shellUpdateContextPanel();
  if (shellState.view === 'dashboard') shellRenderDashboard();
}

function shellRefreshDynamicUI() {
  if (shellState.view === 'graph' && window.knowledgeGraph) window.knowledgeGraph.render();
  if (typeof renderChats === 'function') renderChats();
  if (typeof renderFiles === 'function') renderFiles();
  if (typeof renderDocumentOptions === 'function') renderDocumentOptions();
  if (typeof renderAgentMessages === 'function') renderAgentMessages();
  if (typeof renderCourse === 'function' && shellActiveChat()?.documentId) {
    const answer = document.querySelector('#course-view .interactive-answer');
    const draft = answer?.value;
    const focused = answer && document.activeElement === answer;
    const start = focused ? answer.selectionStart : null;
    const end = focused ? answer.selectionEnd : null;
    renderCourse();
    const restored = document.querySelector('#course-view .interactive-answer');
    if (restored && draft !== undefined) {
      restored.value = draft;
      if (focused) { restored.focus(); restored.setSelectionRange(start, end); }
    }
  }
  if (typeof roadmap !== 'undefined' && roadmap && typeof renderRoadmap === 'function') renderRoadmap();
  else if (typeof renderRoadmapPreview === 'function') renderRoadmapPreview();
  if (typeof updateProcessButton === 'function') updateProcessButton();
  shellRenderCourseList();
  shellRenderDashboard();
  shellSyncCourseView();
  shellUpdateHeading(shellState.view);
  shellUpdateContextPanel();
  shellApplyChatSearch();
  shellApplyLibraryFilter();
}

function shellBindEvents() {
  for (const button of document.querySelectorAll('.nav-item[data-view]')) {
    button.addEventListener('click', () => {
      const view = button.dataset.view;
      if (view === 'course') shellOpenMyLearning();
      else shellSetView(view);
    });
  }
  const brand = document.getElementById('brand-link');
  if (brand) brand.addEventListener('click', event => {
    event.preventDefault();
    shellSetView('dashboard');
  });
  const collapse = document.getElementById('sidebar-collapse');
  if (collapse) collapse.addEventListener('click', shellToggleSidebar);
  const mobileMenu = document.getElementById('mobile-menu-toggle');
  if (mobileMenu) mobileMenu.addEventListener('click', shellOpenSidebar);
  const sidebarBackdrop = document.getElementById('sidebar-backdrop');
  if (sidebarBackdrop) sidebarBackdrop.addEventListener('click', shellCloseSidebar);
  const contextToggle = document.getElementById('context-toggle');
  if (contextToggle) contextToggle.addEventListener('click', shellToggleContext);
  const contextClose = document.getElementById('context-close');
  if (contextClose) contextClose.addEventListener('click', shellCloseContext);
  const contextBackdrop = document.getElementById('context-backdrop');
  if (contextBackdrop) contextBackdrop.addEventListener('click', shellCloseContext);

  const bind = (id, handler) => {
    const node = document.getElementById(id);
    if (node) node.addEventListener('click', handler);
  };
  bind('quick-create', shellOpenCreate);
  bind('sidebar-new-course', shellOpenCreate);
  bind('library-new-course', shellOpenCreate);
  bind('course-empty-create', shellOpenCreate);
  bind('quick-chat', shellOpenChat);
  bind('quick-library', shellOpenLibrary);
  bind('course-empty-library', shellOpenLibrary);
  bind('quick-graph', shellOpenGraph);
  bind('dashboard-view-courses', shellOpenMyLearning);
  bind('settings-button', shellOpenSettings);
  bind('chat-open-course', () => {
    if (shellActiveChat()?.documentId) shellSetView('course');
    else shellOpenCreate();
  });
  bind('chat-new', () => {
    if (typeof createChat === 'function') {
      createChat(shellT('New chat'));
      if (typeof renderChats === 'function') renderChats();
      if (typeof renderAgentMessages === 'function') renderAgentMessages();
    }
    shellSetView('chat', { focus: 'agent-input' });
  });

  const chatSearch = document.getElementById('chat-search');
  if (chatSearch) chatSearch.addEventListener('input', shellApplyChatSearch);
  const librarySearch = document.getElementById('library-search');
  if (librarySearch) librarySearch.addEventListener('input', shellApplyLibraryFilter);
  for (const chip of document.querySelectorAll('[data-library-filter]')) {
    chip.addEventListener('click', () => {
      shellState.libraryFilter = chip.dataset.libraryFilter || 'all';
      for (const other of document.querySelectorAll('[data-library-filter]')) {
        other.classList.toggle('active', other === chip);
      }
      shellApplyLibraryFilter();
    });
  }
  const graphDocument = document.getElementById('graph-document');
  if (graphDocument) graphDocument.addEventListener('change', () => {
    if (typeof window.selectDocumentForActiveChat === 'function') {
      window.selectDocumentForActiveChat(graphDocument.value);
    }
    if (shellActiveChat()?.documentId && typeof loadGraph === 'function') loadGraph(true);
    shellUpdateContextPanel();
  });

  document.addEventListener('uilanguagechange', shellRefreshDynamicUI);
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    shellCloseSettings();
    shellCloseSidebar();
    if (shellIsMobile() && shellState.mobileContextOpen) shellCloseContext();
  });
  window.addEventListener('hashchange', () => {
    const view = shellParseHashView();
    if (view && view !== shellState.view) shellSetView(view, { fromHash: true });
  });
  window.addEventListener('resize', () => shellUpdateContextPanel());
}

function shellInit() {
  if (shellState.initialized) return;
  shellState.initialized = true;
  shellState.sidebarCollapsed = shellReadStorage(SHELL_STORAGE.sidebar, '0') === '1';
  shellState.contextOpen = shellReadStorage(SHELL_STORAGE.context, '1') !== '0';
  shellApplySidebarState();
  shellBindEvents();
  shellRenderCourseList();
  shellRenderDashboard();
  shellSyncCourseView();
  const initial = shellParseHashView() || shellReadStorage(SHELL_STORAGE.view, 'dashboard');
  shellSetView(SHELL_VIEW_IDS.includes(initial) ? initial : 'dashboard', { fromHash: true });
  document.documentElement.classList.add('shell-ready');
}

window.lmsShell = {
  setView: shellSetView,
  getView: () => shellState.view,
  openDashboard: () => shellSetView('dashboard'),
  openMyLearning: shellOpenMyLearning,
  openCourseForDocument: shellOpenCourseForDocument,
  openChat: shellOpenChat,
  openCreate: shellOpenCreate,
  openLibrary: shellOpenLibrary,
  openGraph: shellOpenGraph,
  toggleSidebar: shellToggleSidebar,
  toggleContext: shellToggleContext,
  openOutline: shellOpenOutline,
  closeContext: shellCloseContext,
  onActiveChatChanged: shellOnActiveChatChanged,
  refreshCourseChrome: shellRefreshCourseChrome,
  onCourseCreated: shellOnCourseCreated,
  hideCreationResult: shellHideCreationResult,
  applyChatSearch: shellApplyChatSearch,
  applyLibraryFilter: shellApplyLibraryFilter,
  afterAtomNavigate: shellAfterAtomNavigate,
  refreshDynamicUI: shellRefreshDynamicUI,
  openSettings: shellOpenSettings,
};

shellInit();
