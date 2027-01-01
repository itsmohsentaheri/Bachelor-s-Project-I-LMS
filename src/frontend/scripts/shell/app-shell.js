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
  initialized: false,
  outlineOpen: false,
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
  const atoms = Array.isArray(data?.atoms) ? data.atoms : null;
  const snapshot = chat.courseCompletion?.documentId === chat.documentId ? chat.courseCompletion : null;
  const total = atoms?.length ?? snapshot?.total;
  if (!Number.isInteger(total) || total < 1) return null;
  const done = atoms ? atoms.filter(atom => atom.status === 'complete').length : snapshot.done;
  const chapters = Array.isArray(data?.chapters) ? data.chapters : [];
  const chaptersDone = chapters.filter(chapter => chapter.quiz_complete || chapter.complete).length;
  return {
    done,
    total,
    percent: Math.round((done / total) * 100),
    chapters: chapters.length,
    chaptersDone,
    mode: data?.mode || chat.courseMode || 'knowledge_graph',
  };
}

function shellModeLabel(mode) {
  return shellT(mode === 'linear' ? 'Linear reading path' : 'Knowledge graph');
}

function shellCourseEntries(recent = false) {
  const entries = [];
  const seenDocs = new Set();
  const courses = shellAllChats();
  const ordered = recent ? [...courses].sort((first, second) =>
    (second.learningVisitedAt || 0) - (first.learningVisitedAt || 0)) : courses;
  for (const chat of ordered) {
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
  for (const [id, target] of Object.entries({ 'help-toggle': 'chat' })) {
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
  const next = ['create', 'graph'].includes(view) ? 'library' : (SHELL_VIEW_IDS.includes(view) ? view : 'dashboard');
  const previous = shellState.view;
  shellState.view = next;
  const outlineToggle = document.getElementById('sidebar-mode-toggle');
  if (outlineToggle) outlineToggle.hidden = next !== 'course';
  if (next !== 'course') shellSetSidebarMode(false);
  else if (previous !== 'course' || !shellState.initialized) shellSetSidebarMode(false);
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
    const chat = shellActiveChat();
    if (chat?.documentId) {
      chat.learningVisitedAt = Date.now();
      if (typeof saveWorkspace === 'function') saveWorkspace();
    }
    shellSyncCourseView();
    if (typeof renderRoadmapPreview === 'function') renderRoadmapPreview();
  } else if (next === 'chat') {
    if (typeof renderAgentMessages === 'function') renderAgentMessages();
    shellRenderChatContext();
  } else if (next === 'library') {
    if (typeof renderFiles === 'function') renderFiles();
    shellApplyLibraryFilter();
    if (shellLibraryGraphOpen()) shellRefreshLibraryGraph(false);
    if (typeof updateProcessButton === 'function') updateProcessButton();
  }
  if (typeof syncLessonConversation === 'function') syncLessonConversation();
  if (next === 'course' && typeof renderAgentMessages === 'function') renderAgentMessages();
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

function shellOpenCourseForDocument(docId, chatId, view = 'course') {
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
  shellSetView(view);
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
  shellSetView('library');
  document.getElementById('upload-panel')?.scrollIntoView?.({ block: 'nearest' });
}

function shellOpenLibrary() {
  shellSetView('library');
}

function shellOpenCourseFiles() {
  const dialog = document.getElementById('course-files-dialog');
  if (!dialog || dialog.open) return;
  const caption = document.getElementById('course-files-caption');
  const downloads = document.getElementById('course-files-downloads');
  const chat = shellActiveChat();
  const doc = chat?.documentId ? shellAllDocs().find(item => item.id === chat.documentId) : null;
  const uploads = shellAllUploads();
  const matches = item => chat?.documentId && item.result?.documentId === chat.documentId;
  const upload = uploads.find(item => chat && item.chatId === chat.id && (!chat.documentId || matches(item))) || uploads.find(matches);
  const original = upload?.sourceDeleted ? null : upload && !upload.sourceUnavailable && (upload.sourceUrl || upload.id)
    ? librarySourceAction(upload)
    : doc?.sourceUrl ? libraryDownloadLink(shellT('Download original'), doc.sourceUrl, doc.name) : null;
  const isLinear = (upload?.result?.mode || doc?.mode || chat?.courseMode) === 'linear';
  const resultLabel = isLinear ? shellT('Download reading path') : shellT('Download graph file');
  const result = upload?.result && !upload.resultUnavailable ? libraryResultAction(upload, resultLabel)
    : doc?.graphDownloadUrl ? libraryDownloadLink(resultLabel, doc.graphDownloadUrl, 'graph.csv') : null;
  const progress = chat?.documentId ? libraryDownloadLink(shellT('Learning progress'), `/api/agent/learning-progress?chat_id=${encodeURIComponent(chat.id)}&document_id=${encodeURIComponent(chat.documentId)}`, 'learning-progress.json') : null;
  downloads.replaceChildren(...[original, result, progress].filter(Boolean));
  if (!original && !result && !progress) downloads.append(shellEl('p', 'context-caption', shellT('No downloadable files for this course.')));
  caption.textContent = doc?.name || upload?.file?.name || (chat?.documentId ? chat.courseName || chat.title || '' : '');
  caption.hidden = !caption.textContent;
  dialog.showModal();
}

function shellOpenGraph(docId, chatId) {
  if (typeof docId === 'string' && docId) shellOpenCourseForDocument(docId, chatId, 'library');
  else shellSetView('library');
  const panel = document.getElementById('graph-panel');
  if (!panel) return;
  panel.open = true;
  panel.scrollIntoView?.({ block: 'start' });
}

function shellOpenLearningGraph() {
  const dialog = document.getElementById('learning-graph-dialog');
  const select = document.getElementById('learning-graph-document');
  const chat = shellActiveChat();
  if (!dialog || !select || !window.learningGraph || dialog.open) return;
  const docs = shellAllDocs();
  const ids = new Map();
  if (chat?.documentId) ids.set(chat.documentId, chat.courseName || chat.title || '');
  for (const item of shellAllUploads()) {
    const id = item.result?.documentId;
    if (chat && item.chatId === chat.id && id && !ids.has(id)) ids.set(id, item.file?.name || '');
  }
  select.replaceChildren(...Array.from(ids, ([id, fallback]) => new Option(
    docs.find(doc => doc.id === id)?.name || fallback || shellT('Document'), id)));
  select.hidden = ids.size < 2;
  const load = () => {
    const id = select.value;
    window.learningGraph.load(true, null, chat && ids.has(id) ? { ...chat, documentId: id } : null);
  };
  select.onchange = load;
  dialog.showModal();
  load();
}

/* ── Sidebar ────────────────────────────────────────────────────────────── */

function shellSetSidebarMode(outline) {
  shellState.outlineOpen = outline;
  document.getElementById('app-shell')?.classList.toggle('outline-active', outline);
  const navigation = document.getElementById('sidebar-navigation');
  const panel = document.getElementById('sidebar-outline');
  if (navigation) navigation.inert = outline;
  if (panel) panel.inert = !outline;
  const toggle = document.getElementById('sidebar-mode-toggle');
  if (!toggle) return;
  const visible = outline && (!shellState.sidebarCollapsed || shellIsMobile());
  const label = visible ? 'Show navigation' : 'Show course outline';
  toggle.setAttribute('aria-expanded', String(visible));
  toggle.setAttribute('aria-label', shellT(label));
  toggle.setAttribute('title', shellT(label));
  const text = toggle.querySelector('.sidebar-mode-label');
  if (text) { const name = visible ? 'Navigation' : 'Course outline'; text.dataset.i18n = name; text.textContent = shellT(name); }
  shellUpdateSidebarSlide(outline ? 1 : 0);
}

function shellUpdateSidebarSlide(progress) {
  const frame = document.querySelector('.sidebar-mode-frame');
  if (!frame) return;
  const travel = Math.max(0, frame.clientHeight - 48);
  frame.style.setProperty('--sidebar-slide', `${travel * Math.max(0, Math.min(1, progress))}px`);
}

function shellToggleSidebarMode() {
  if (shellState.sidebarCollapsed && !shellIsMobile()) {
    shellState.sidebarCollapsed = false;
    shellWriteStorage(SHELL_STORAGE.sidebar, '0');
    shellApplySidebarState();
    shellSetSidebarMode(true);
  } else shellSetSidebarMode(!shellState.outlineOpen);
}

function shellBindSidebarSlider() {
  const handle = document.getElementById('sidebar-mode-toggle');
  const frame = document.querySelector('.sidebar-mode-frame');
  if (!handle || !frame) return;
  let suppressClick = false;
  handle.addEventListener('click', event => {
    if (suppressClick) { event.preventDefault(); suppressClick = false; return; }
    shellToggleSidebarMode();
  });
  handle.addEventListener('keydown', event => {
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
    event.preventDefault();
    if (shellState.sidebarCollapsed && !shellIsMobile()) shellToggleSidebarMode();
    else shellSetSidebarMode(event.key === 'ArrowUp');
  });
  handle.addEventListener('pointerdown', event => {
    if (event.button !== 0 || (shellState.sidebarCollapsed && !shellIsMobile())) return;
    const travel = Math.max(0, frame.clientHeight - 48);
    if (!travel) return;
    const startY = event.clientY;
    const startProgress = shellState.outlineOpen ? 1 : 0;
    let progress = startProgress;
    let moved = false;
    handle.setPointerCapture(event.pointerId);
    const move = moveEvent => {
      if (moveEvent.pointerId !== event.pointerId) return;
      const distance = moveEvent.clientY - startY;
      if (Math.abs(distance) > 5) moved = true;
      if (!moved) return;
      frame.classList.add('is-dragging');
      progress = Math.max(0, Math.min(1, startProgress - distance / travel));
      shellUpdateSidebarSlide(progress);
    };
    const finish = endEvent => {
      if (endEvent.pointerId !== event.pointerId) return;
      frame.classList.remove('is-dragging');
      if (moved) {
        suppressClick = true;
        window.setTimeout(() => { suppressClick = false; }, 0);
        const distance = endEvent.clientY - startY;
        const changed = Math.abs(distance) >= Math.min(60, travel * .2);
        shellSetSidebarMode(endEvent.type === 'pointercancel' || !changed ? Boolean(startProgress) : distance < 0);
      }
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', finish);
      handle.removeEventListener('pointercancel', finish);
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', finish);
    handle.addEventListener('pointercancel', finish);
  });
  const refresh = () => shellUpdateSidebarSlide(shellState.outlineOpen ? 1 : 0);
  window.addEventListener('resize', refresh);
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(refresh).observe(frame);
  refresh();
}

function shellApplySidebarState() {
  const shell = document.getElementById('app-shell');
  if (!shell) return;
  shell.classList.toggle('sidebar-collapsed', shellState.sidebarCollapsed);
  const resizer = document.getElementById('sidebar-resizer');
  if (resizer) resizer.hidden = shellState.sidebarCollapsed;
  const collapse = document.getElementById('sidebar-collapse');
  if (collapse) {
    collapse.setAttribute('aria-expanded', String(!shellState.sidebarCollapsed));
    collapse.setAttribute('aria-label', shellT(shellState.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'));
    collapse.setAttribute('title', shellT(shellState.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'));
  }
  shellSetSidebarMode(shellState.outlineOpen);
}

function shellInitResizers() {
  const sidebar = document.getElementById('app-sidebar');
  const sidebarHandle = document.getElementById('sidebar-resizer');
  const workspace = document.querySelector('.course-workspace');
  const study = document.getElementById('course-chat-slot');
  const studyHandle = document.getElementById('study-resizer');
  if (!sidebar || !sidebarHandle || !workspace || !study || !studyHandle) return;

  const properties = [
    ['lms-sidebar-width', document.documentElement, '--sidebar-w'],
    ['lms-study-panel-width', workspace, '--study-panel-width'],
    ['lms-study-panel-height', workspace, '--study-panel-height'],
  ];
  for (const [key, element, property] of properties) {
    const value = Number(shellReadStorage(key, ''));
    if (Number.isFinite(value) && value > 0) element.style.setProperty(property, `${value}px`);
  }

  function settings(handle) {
    const isSidebar = handle === sidebarHandle;
    const stacked = !isSidebar && workspace.getBoundingClientRect().width <= 720;
    const target = isSidebar ? sidebar : study;
    const rect = target.getBoundingClientRect();
    const container = workspace.getBoundingClientRect();
    const content = document.getElementById('course-content') || workspace.querySelector('.course-content');
    const availableHeight = content?.getBoundingClientRect().height || container.height;
    const min = isSidebar ? 200 : stacked ? 140 : 260;
    const max = isSidebar ? Math.max(min, Math.min(420, window.innerWidth - 320))
      : stacked ? Math.max(min, availableHeight - 170) : Math.max(min, Math.min(720, container.width - 300));
    return {
      stacked, min, max, value: stacked ? rect.height : rect.width,
      key: isSidebar ? 'lms-sidebar-width' : stacked ? 'lms-study-panel-height' : 'lms-study-panel-width',
      element: isSidebar ? document.documentElement : workspace,
      property: isSidebar ? '--sidebar-w' : stacked ? '--study-panel-height' : '--study-panel-width',
      direction: stacked ? -1 : (document.documentElement.dir === 'rtl' ? -1 : 1) * (isSidebar ? 1 : -1),
    };
  }

  function update(handle) {
    const current = settings(handle);
    handle.setAttribute('aria-orientation', current.stacked ? 'horizontal' : 'vertical');
    handle.setAttribute('aria-valuemin', String(Math.round(current.min)));
    handle.setAttribute('aria-valuemax', String(Math.round(current.max)));
    handle.setAttribute('aria-valuenow', String(Math.round(Math.max(current.min, Math.min(current.max, current.value)))));
  }

  function apply(handle, current, value, persist) {
    const next = Math.round(Math.max(current.min, Math.min(current.max, value)));
    current.element.style.setProperty(current.property, `${next}px`);
    if (persist) shellWriteStorage(current.key, String(next));
    update(handle);
  }

  for (const handle of [sidebarHandle, studyHandle]) {
    handle.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      event.preventDefault();
      const current = settings(handle);
      const start = current.stacked ? event.clientY : event.clientX;
      handle.setPointerCapture(event.pointerId);
      const move = moveEvent => {
        if (moveEvent.pointerId !== event.pointerId) return;
        const coordinate = current.stacked ? moveEvent.clientY : moveEvent.clientX;
        apply(handle, current, current.value + (coordinate - start) * current.direction, false);
      };
      const finish = endEvent => {
        if (endEvent.pointerId !== event.pointerId) return;
        const coordinate = current.stacked ? endEvent.clientY : endEvent.clientX;
        apply(handle, current, current.value + (coordinate - start) * current.direction, true);
        handle.removeEventListener('pointermove', move);
        handle.removeEventListener('pointerup', finish);
        handle.removeEventListener('pointercancel', finish);
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', finish);
      handle.addEventListener('pointercancel', finish);
    });
    handle.addEventListener('keydown', event => {
      const current = settings(handle);
      const positive = current.stacked ? 'ArrowDown' : 'ArrowRight';
      const negative = current.stacked ? 'ArrowUp' : 'ArrowLeft';
      let next;
      if (event.key === 'Home') next = current.min;
      else if (event.key === 'End') next = current.max;
      else if (event.key === positive || event.key === negative) {
        next = current.value + (event.key === positive ? 1 : -1) * current.direction * (event.shiftKey ? 50 : 16);
      } else return;
      event.preventDefault();
      apply(handle, current, next, true);
    });
  }
  const refresh = () => { update(sidebarHandle); update(studyHandle); };
  window.addEventListener('resize', refresh);
  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(refresh);
    observer.observe(workspace);
    observer.observe(sidebar);
    observer.observe(study);
  }
  refresh();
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
  if (!window.confirm(shellT('Are you sure you want to delete this course? Its chats, files, graph, and progress will be permanently deleted.'))) return;
  button.disabled = true;
  try {
    for (const item of relatedUploads) {
      await deleteStoredFile(`${item.id}:source`);
      await deleteStoredFile(`${item.id}:result`);
    }
    const ids = [...new Set([...chatIds, ...relatedUploads.map(item => item.id).filter(Boolean)])];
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
  const showable = view === 'chat' || view === 'graph';
  if (toggle) toggle.hidden = !showable;
  if (!showable) {
    const outline = document.getElementById('roadmap-toggle');
    if (outline) {
      outline.setAttribute('aria-expanded', 'false');
      outline.classList.remove('primary');
    }
    panel.hidden = true;
    if (backdrop) backdrop.hidden = true;
    return;
  }
  const open = shellIsMobile()
    ? Boolean(shellState.mobileContextOpen)
    : Boolean(shellState.contextOpen);
  panel.hidden = !open;
  const outline = document.getElementById('roadmap-toggle');
  if (outline) {
    outline.setAttribute('aria-expanded', String(view === 'course' && open));
    outline.classList.toggle('primary', view === 'course' && open);
  }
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

function shellToggleOutline() {
  if (shellState.view === 'course') {
    shellToggleContext();
    if (!document.getElementById('context-panel')?.hidden && typeof scheduleOutline === 'function') scheduleOutline(shellActiveChat());
    return;
  }
  if (shellState.view !== 'course') shellOpenMyLearning();
  if (shellIsMobile()) shellState.mobileContextOpen = true;
  else {
    shellState.contextOpen = true;
    shellWriteStorage(SHELL_STORAGE.context, '1');
  }
  shellUpdateContextPanel();
  if (typeof scheduleOutline === 'function') scheduleOutline(shellActiveChat());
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
  if (shellIsMobile()) { shellCloseContext(); shellCloseSidebar(); }
}

/* ── Dashboard ──────────────────────────────────────────────────────────── */

function shellRenderContinue(entries) {
  const host = document.getElementById('dashboard-continue');
  if (!host) return;
  host.replaceChildren();
  const activeId = typeof activeChatId !== 'undefined' ? activeChatId : '';
  const entry = entries[0]?.chat?.learningVisitedAt ? entries[0]
    : entries.find(item => item.chatId && item.chatId === activeId) || entries[0];
  const heading = document.getElementById('continue-heading');
  if (heading) heading.textContent = shellT(entry ? 'Continue learning' : 'Create course');
  if (!entry) {
    host.append(shellEl('p', 'shell-note', shellT('Choose a PDF to start your first course.')));
    return;
  }
  const card = shellEl('div', 'continue-card');
  const title = shellEl('strong', 'continue-card-title', entry.title);
  title.title = entry.title;
  const action = shellEl('button', 'btn primary', shellT('Continue'));
  action.type = 'button';
  action.addEventListener('click', () => shellOpenCourseForDocument(entry.docId, entry.chatId));
  const summary = shellEl('div', 'resume-summary');
  summary.append(title);
  if (entry.progress) {
    const {done, total, percent} = entry.progress;
    summary.append(shellEl('span', 'progress-row-meta', shellT('{done}/{total} atoms', {done, total})));
    const bar = shellProgressBar(percent);
    bar.setAttribute('aria-label', entry.title);
    summary.append(bar);
  }
  card.append(summary, action);
  host.append(card);
}

function shellRenderRecentProgress(entries) {
  const host = document.getElementById('dashboard-recent-progress');
  if (!host) return;
  host.replaceChildren();
  if (!entries.length) {
    host.append(shellEl('p', 'shell-note', shellT('No courses yet')));
    return;
  }
  for (const entry of entries.slice(0, 5)) {
    const row = shellEl('div', 'progress-row');
    const top = shellEl('div', 'progress-row-head');
    const open = shellEl('button', 'text-button', entry.title);
    open.type = 'button';
    open.title = entry.title;
    open.addEventListener('click', () => shellOpenCourseForDocument(entry.docId, entry.chatId));
    const percent = entry.progress?.percent ?? (entry.chat ? null : 0);
    top.append(open);
    row.append(top);
    if (percent === null) {
      const bar = shellProgressBar(0);
      bar.removeAttribute('aria-valuenow');
      bar.setAttribute('aria-label', entry.title);
      row.append(bar);
      row.append(shellEl('span', 'progress-row-meta', shellT('Open to load progress.')));
    } else {
      top.append(shellEl('span', '', `${percent}%`));
      const bar = shellProgressBar(percent);
      bar.setAttribute('aria-label', entry.title);
      row.append(bar);
    }
    host.append(row);
  }
}

const dashboardProgressRequests = new WeakMap();

function shellLoadRecentProgress(entries) {
  if (typeof roadmapRequest !== 'function' || typeof rememberRoadmap !== 'function') return;
  for (const entry of entries.slice(0, 5)) {
    const { chat, docId } = entry;
    if (!chat || entry.progress || dashboardProgressRequests.get(chat) === docId) continue;
    if (typeof roadmapLoads !== 'undefined' && roadmapLoads.has(roadmapKey(chat))) continue;
    dashboardProgressRequests.set(chat, docId);
    void roadmapRequest('roadmap', {}, chat).then(result => {
      if (chat.documentId === docId && result.document_id === docId &&
          shellAllChats().includes(chat) && !shellProgressFor(chat)) rememberRoadmap(chat, result);
    }).catch(() => {});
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
  const entries = shellCourseEntries(true);
  shellRenderContinue(entries);
  shellRenderRecentProgress(entries);
  if (shellState.view === 'dashboard') shellLoadRecentProgress(entries);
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
    const emptyProgress = document.getElementById('course-progress-empty');
    if (emptyProgress) emptyProgress.hidden = Boolean(progress);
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

function shellLibraryGraphOpen() {
  return shellState.view === 'library' && document.getElementById('graph-panel')?.open;
}

function shellRefreshLibraryGraph(showErrors) {
  shellSyncGraphDocument();
  if (shellActiveChat()?.documentId && typeof loadGraph === 'function') loadGraph(showErrors);
  else if (typeof renderGraphPreview === 'function') renderGraphPreview();
}

/* ── Library filters and chat search ────────────────────────────────────── */

function shellApplyChatSearch() {
  const input = document.getElementById('chat-search');
  const list = document.getElementById('chat-list');
  if (!input || !list) return;
  const query = window.normalizeSearchText(input.value);
  let visible = 0;
  for (const item of list.querySelectorAll('.chat-item')) {
    const title = window.normalizeSearchText(item.dataset.title || item.textContent);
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
  const query = window.normalizeSearchText(input?.value);
  const filter = document.getElementById('library-filter')?.value || 'all';
  let visible = 0;
  for (const item of list.querySelectorAll('.library-item')) {
    const categories = (item.dataset.category || '').split(' ');
    const haystack = window.normalizeSearchText(item.dataset.search);
    const match = (filter === 'all' || categories.includes(filter)) && (!query || haystack.includes(query));
    item.hidden = !match;
    if (match) visible += 1;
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

  const paletteGroup = shellEl('div', 'settings-group');
  paletteGroup.append(shellEl('h3', '', shellT('Color palette')));
  const paletteRow = shellEl('div', 'palette-options');
  paletteRow.setAttribute('role', 'group');
  paletteRow.setAttribute('aria-label', shellT('Color palette'));
  for (const [value, label] of [['forest', 'Forest'], ['ocean', 'Ocean'], ['plum', 'Plum'], ['clay', 'Clay'], ['slate', 'Slate']]) {
    const button = shellEl('button', 'palette-option');
    button.type = 'button';
    button.dataset.palette = value;
    button.setAttribute('aria-pressed', String((window.uiPalette || 'forest') === value));
    const swatch = shellEl('span', 'palette-swatch');
    swatch.setAttribute('aria-hidden', 'true');
    button.append(swatch, shellEl('span', '', shellT(label)));
    button.addEventListener('click', () => {
      if (typeof window.setUIPalette === 'function') window.setUIPalette(value);
      for (const option of paletteRow.querySelectorAll('.palette-option')) {
        option.setAttribute('aria-pressed', String(option === button));
      }
    });
    paletteRow.append(button);
  }
  paletteGroup.append(paletteRow);
  panel.append(paletteGroup);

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
  if (shellLibraryGraphOpen()) shellRefreshLibraryGraph(false);
  shellUpdateContextPanel();
}

function shellRefreshCourseChrome() {
  shellRenderCourseList();
  shellSyncCourseView();
  if (shellState.view === 'course') shellUpdateContextPanel();
  if (shellState.view === 'dashboard') shellRenderDashboard();
}

function shellRefreshDynamicUI() {
  shellSetSidebarMode(shellState.outlineOpen);
  if (shellLibraryGraphOpen()) window.knowledgeGraph?.render();
  if (typeof renderChats === 'function') renderChats();
  if (typeof renderFiles === 'function') renderFiles();
  if (typeof renderDocumentOptions === 'function') renderDocumentOptions();
  if (typeof renderAgentMessages === 'function') renderAgentMessages();
  const progress = shellActiveChat()?.progress;
  if (progress && typeof showProgress === 'function') showProgress(progress);
  if (typeof renderCourse === 'function' && shellActiveChat()?.documentId) {
    const answer = document.querySelector('#course-view .interactive-answer, #course-chat-slot .interactive-answer');
    const draft = answer?.value;
    const focused = answer && document.activeElement === answer;
    const start = focused ? answer.selectionStart : null;
    const end = focused ? answer.selectionEnd : null;
    renderCourse();
    const restored = document.querySelector('#course-view .interactive-answer, #course-chat-slot .interactive-answer');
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
  shellBindSidebarSlider();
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
  bind('course-empty-create', shellOpenCreate);
  bind('quick-chat', shellOpenChat);
  bind('course-chat-close', closeAtomHelp);
  document.getElementById('course-chat-slot')?.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !event.isComposing) {
      event.stopPropagation();
      closeAtomHelp();
    }
  });
  bind('quick-library', shellOpenLibrary);
  bind('course-files-library', () => {
    document.getElementById('course-files-dialog')?.close();
    shellOpenLibrary();
  });
  bind('course-empty-library', shellOpenLibrary);
  for (const name of ['details', 'progress', 'atoms']) {
    bind(`course-${name}-open`, () => {
      const dialog = document.getElementById(`course-${name}-dialog`);
      if (dialog && !dialog.open) dialog.showModal();
    });
  }
  bind('question-history-open', () => { if (typeof openQuestionHistory === 'function') void openQuestionHistory(); });
  bind('quick-graph', shellOpenGraph);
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
  document.getElementById('library-filter')?.addEventListener('change', shellApplyLibraryFilter);
  document.getElementById('graph-panel')?.addEventListener('toggle', () => {
    if (shellLibraryGraphOpen()) shellRefreshLibraryGraph(true);
  });
  const graphDocument = document.getElementById('graph-document');
  if (graphDocument) graphDocument.addEventListener('change', () => {
    if (graphDocument.value) shellOpenCourseForDocument(graphDocument.value, '', 'library');
  });
  document.getElementById('learning-graph-dialog')?.addEventListener('close', event => {
    if (!event.currentTarget.open) window.learningGraph?.reset();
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
  window.addEventListener('resize', () => {
    shellUpdateContextPanel();
  });
}

function shellInit() {
  if (shellState.initialized) return;
  shellState.initialized = true;
  shellState.sidebarCollapsed = shellReadStorage(SHELL_STORAGE.sidebar, '0') === '1';
  shellState.contextOpen = shellReadStorage(SHELL_STORAGE.context, '1') !== '0';
  shellApplySidebarState();
  shellInitResizers();
  shellBindEvents();
  shellRenderCourseList();
  shellRenderDashboard();
  shellSyncCourseView();
  const initial = shellParseHashView() || shellReadStorage(SHELL_STORAGE.view, 'dashboard');
  shellSetView(SHELL_VIEW_IDS.includes(initial) ? initial : 'dashboard', { fromHash: true });
  document.documentElement.classList.add('shell-ready');
}

window.lmsShell = {
  deleteCourse: shellDeleteCourse,
  setView: shellSetView,
  getView: () => shellState.view,
  openDashboard: () => shellSetView('dashboard'),
  openMyLearning: shellOpenMyLearning,
  openCourseForDocument: shellOpenCourseForDocument,
  openChat: shellOpenChat,
  openCreate: shellOpenCreate,
  openLibrary: shellOpenLibrary,
  openCourseFiles: shellOpenCourseFiles,
  openGraph: shellOpenGraph,
  openLearningGraph: shellOpenLearningGraph,
  toggleSidebar: shellToggleSidebar,
  toggleContext: shellToggleContext,
  toggleOutline: shellToggleOutline,
  closeContext: shellCloseContext,
  onActiveChatChanged: shellOnActiveChatChanged,
  refreshCourseChrome: shellRefreshCourseChrome,
  onCourseCreated: shellOnActiveChatChanged,
  applyChatSearch: shellApplyChatSearch,
  applyLibraryFilter: shellApplyLibraryFilter,
  afterAtomNavigate: shellAfterAtomNavigate,
  refreshDynamicUI: shellRefreshDynamicUI,
  openSettings: shellOpenSettings,
};

shellInit();
