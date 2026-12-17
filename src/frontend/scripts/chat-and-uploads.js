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
        label.textContent = 'Prompt sent Â· Waiting for a replyâ€¦';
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
  // Knowledge-graph courses begin with the goal interview, not an opening quiz.
  const knowledgeGraph = chat?.courseMode === 'knowledge_graph' || roadmap?.mode === 'knowledge_graph';
  learningStart.hidden = !hasDocument || knowledgeGraph || (choice === 'yes' && !canRetryOpeningQuiz) || choice === 'no' || choice === 'complete';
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
    heading.textContent = `Test attempt ${attemptIndex + 1} Â· Score: ${attempt.score}%`;
    section.append(heading);
    (attempt.review || []).forEach((item, index) => {
      const row = document.createElement(attempt.mode === 'socratic' ? 'div' : 'p');
      if (attempt.mode === 'socratic') {
        row.className = 'socratic-history';
        row.append(
          socraticMessage(`Tutor Â· Question ${index + 1}`, item.question, 'tutor'),
          socraticMessage('You', item.answer, 'learner'),
          socraticMessage('Tutor Â· Follow-up', item.probe, 'tutor'),
          socraticMessage('You Â· Reflection', item.reflection, 'learner'),
          socraticMessage(`Score Â· ${item.score}%`, item.feedback, 'score'),
        );
        section.append(row);
        return;
      }
      const question = item.question ? `${item.question} ` : '';
      appendMarkdownInline(row, `${index + 1}. ${question}Your answer: ${item.selected} Â· Correct: ${item.answer}. ${item.explanation}`);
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
    ? 'Course progress Â· Onboarding' : `Atom ${currentIndex + 1} of ${atoms.length}`;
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
    const listValue = (value, fallback = 'â€”') => Array.isArray(value)
      ? (value.length ? value.map(item => item && typeof item === 'object' ? item.title || item.name || item.id || JSON.stringify(item) : item).join(', ') : fallback)
      : value == null || value === '' ? fallback : String(value);
    const misconceptionValue = Array.isArray(atom.misconceptions)
      ? atom.misconceptions.map(item => item && typeof item === 'object' ? item.description || item.title || JSON.stringify(item) : item).join('; ')
      : listValue(atom.misconceptions);
    const values = [
      ['Status', (atom.status || 'not_started').replaceAll('_', ' ')],
      ['Topic', atom.chapter || 'â€”'],
      ['Type', atom.type || 'â€”'],
      ['Estimated time', atom.estimated_time_min ? `${atom.estimated_time_min} min` : 'â€”'],
      ['Difficulty', atom.difficulty_weight ?? 'â€”'],
      ['Attempts', atom.attempts ?? 0],
      ['Score', atom.score == null ? 'â€”' : `${atom.score}%`],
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
  maybeStartOnboarding();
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
  item.state = 'Interrupted â€” process again';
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
  dbStatus.innerHTML = '<i></i> Checking storageâ€¦';
  let timeout;
  try {
    const response = await Promise.race([
      fetch('/api/database-status', { cache: 'no-store' }),
      new Promise((_, reject) => {
        timeout = setTimeout(() => reject(Object.assign(new Error('Storage status timed out.'), { name: 'StatusTimeoutError' })), 15000);
      })
    ]);
    const body = await response.json().catch(() => ({}));
    if (response.ok && body.ok) {
      dbReady = true;
      dbStatus.className = 'db-status ok';
      dbStatus.innerHTML = '<i></i> PostgreSQL + Neo4j connected';
    } else {
      dbStatus.className = 'db-status bad';
      dbStatus.innerHTML = `<i></i> Storage not ready: ${body.error || 'unknown error'}`;
    }
  } catch (error) {
    dbStatus.className = 'db-status bad';
    dbStatus.innerHTML = error.name === 'StatusTimeoutError'
      ? '<i></i> Storage check timed out: the server did not answer within 15 seconds.'
      : '<i></i> Storage not ready: the server did not answer the status check.';
  } finally { clearTimeout(timeout); }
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
    meta.textContent = `${formatSize(item.result?.size ?? item.file.size)} Â· ${item.result ? (item.result.mode === 'linear' ? 'Reading path CSV' : 'Graph stored in Neo4j + CSV') : 'Source PDF'}`;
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
    if (item.graphLogUrl) {
      const logLink = document.createElement('a');
      logLink.className = 'download'; logLink.href = item.graphLogUrl;
      logLink.download = 'graph-generation.txt'; logLink.textContent = 'Download process log';
      row.append(logLink);
    }
    fileList.append(row);
    if (item.quizReport) {
      const reportRow = document.createElement('div'); reportRow.className = 'file-row';
      const reportIcon = document.createElement('span'); reportIcon.className = 'file-icon'; reportIcon.textContent = 'MD';
      const reportInfo = document.createElement('div'); reportInfo.className = 'file-info';
      const reportName = document.createElement('div'); reportName.className = 'file-name'; reportName.textContent = 'quiz.md';
      const reportMeta = document.createElement('div'); reportMeta.className = 'file-meta'; reportMeta.textContent = 'Learner assessment Â· quiz report';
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
    meta.textContent = doc.quizReport ? 'Learner assessment Â· quiz report' : doc.graphDownloadUrl ? 'Imported graph Â· available to agent' : 'Saved document Â· available to agent';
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
    if (doc.graphLogUrl) {
      const link = document.createElement('a'); link.className = 'download'; link.href = doc.graphLogUrl; link.download = 'graph-generation.txt'; link.textContent = 'Download process log'; row.append(link);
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

