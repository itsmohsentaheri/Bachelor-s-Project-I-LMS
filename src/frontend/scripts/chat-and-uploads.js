function activeChat() { return chats.find(chat => chat.id === activeChatId) || null; }

function renderChats() {
  chatList.replaceChildren();
  for (const chat of chats) {
    const row = document.createElement('div');
    row.className = `chat-item${chat.id === activeChatId ? ' active' : ''}`;
    const button = document.createElement('button');
    button.className = 'chat-item-open';
    button.type = 'button';
    const title = chat.title && chat.title !== 'New chat' ? chat.title : (window.t ? window.t('New chat') : 'New chat');
    row.dataset.title = title;
    button.title = title;
    const titleNode = document.createElement('span');
    titleNode.className = 'chat-item-title';
    titleNode.textContent = title;
    const messages = Array.isArray(chat.messages) ? chat.messages.length : 0;
    const meta = document.createElement('span');
    meta.className = 'chat-item-meta';
    meta.textContent = messages
      ? (window.t ? window.t('{count} messages', { count: messages }) : `${messages} messages`)
      : (chat.documentId ? (window.t ? window.t('Course') : 'Course') : '');
    meta.hidden = !meta.textContent;
    button.append(titleNode, meta);
    button.addEventListener('click', () => {
      activateChat(chat.id);
      window.lmsShell?.setView?.('chat');
    });
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'icon-button small chat-item-more';
    const moreLabel = window.t('Actions for {title}', { title });
    more.setAttribute('aria-label', moreLabel);
    more.setAttribute('aria-expanded', 'false');
    more.title = moreLabel;
    const dots = document.createElement('span');
    dots.setAttribute('aria-hidden', 'true');
    dots.textContent = '⋯';
    more.append(dots);
    const actions = document.createElement('div');
    actions.className = 'chat-item-actions';
    actions.hidden = true;
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'btn';
    remove.setAttribute('aria-label', window.t(chat.documentId ? 'Delete course: {title}' : 'Delete chat: {title}', { title }));
    remove.textContent = window.t(chat.documentId ? 'Delete course' : 'Delete chat');
    remove.addEventListener('click', () => {
      if (chat.documentId) window.lmsShell?.deleteCourse?.({ docId: chat.documentId }, remove);
      else deleteChat(chat.id);
    });
    const setMenuOpen = open => {
      actions.hidden = !open;
      more.setAttribute('aria-expanded', String(open));
    };
    more.addEventListener('click', () => {
      const open = actions.hidden;
      for (const other of chatList.querySelectorAll('.chat-item-more[aria-expanded="true"]')) {
        if (other !== more) other.click();
      }
      setMenuOpen(open);
    });
    row.addEventListener('focusout', event => {
      if (!row.contains(event.relatedTarget)) setMenuOpen(false);
    });
    row.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || actions.hidden) return;
      event.stopPropagation();
      setMenuOpen(false);
      more.focus();
    });
    actions.append(remove);
    row.append(button, more, actions);
    chatList.append(row);
  }
  window.lmsShell?.applyChatSearch?.();
}

function deleteChat(id) {
  const chat = chats.find(entry => entry.id === id);
  if (!chat) return;
  if (pendingChats.has(id) || (id === activeChatId && courseBusy) ||
      uploads.some(item => item.chatId === id && item.state === 'Processing')) {
    errorNotification(window.t('Wait for this chat’s current activity to finish before deleting it.'));
    return;
  }
  if (!window.confirm(window.t('Delete this chat from this browser? Uploaded files and course progress will be kept.'))) return;
  const wasActive = id === activeChatId;
  chats = chats.filter(entry => entry.id !== id);
  if (wasActive) {
    activeChatId = '';
    if (chats.length) activateChat(chats[0].id, true);
    else createChat('New chat');
  } else {
    saveWorkspace();
    renderChats();
  }
}

function renderAgentMessages() {
  const chat = activeChat();
  agentMessages.replaceChildren();
  if (!chat || !chat.messages?.length) {
    const empty = document.createElement('div');
    empty.className = 'agent-empty';
    empty.textContent = chat?.documentId ? window.t('Ask a question about this document.') : window.t('Select a processed document, then send a question.');
    agentMessages.append(empty);
  } else {
    for (const [index, message] of chat.messages.entries()) {
      const bubble = document.createElement('div');
      bubble.className = `agent-message ${message.role}`;
      const content = document.createElement('div');
      if (message.role === 'assistant') appendMarkdown(content, message.content);
      else { content.textContent = message.content; setTextDirection(content, message.content); }
      bubble.append(content);
      if (message.role === 'user' && index === chat.messages.length - 1 && pendingChats.has(chat.id)) {
        const status = document.createElement('div');
        status.className = 'message-status';
        status.setAttribute('role', 'status');
        const spinner = document.createElement('span');
        spinner.className = 'message-spinner';
        spinner.setAttribute('aria-hidden', 'true');
        const label = document.createElement('span');
        label.textContent = window.t('Prompt sent · Waiting for a reply…');
        status.append(spinner, label);
        bubble.append(status);
      }
      agentMessages.append(bubble);
    }
    agentMessages.scrollTop = agentMessages.scrollHeight;
  }
  agentDocument.value = chat?.documentId || '';
  agentSend.disabled = !chat?.documentId || pendingChats.has(chat.id);
  document.getElementById('chat-clear').disabled = !chat?.messages?.length || pendingChats.has(chat.id);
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
  if (roadmap?.mode === 'knowledge_graph' && !['complete', 'not_needed'].includes(roadmap.onboarding?.status)) {
    if (showAtomList) { showAtomList = false; renderCourse(); }
    errorNotification(window.t('Please complete onboarding before starting the course atoms.'));
    return;
  }
  if (roadmap?.atoms.find(item => item.node_id === nodeId)?.locked) return;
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
  if (kind === 'learner') {
    body.textContent = content || '';
    setTextDirection(body, content || '');
  } else {
    appendMarkdown(body, content || '');
  }
  message.append(speaker, body);
  return message;
}

function renderAtomTestHistory(parent, atom) {
  const history = Array.isArray(atom.test_history) ? atom.test_history : [];
  const attempts = history;
  attempts.forEach((attempt, attemptIndex) => {
    const section = document.createElement('section'); section.className = 'atom-test-review';
    const heading = document.createElement('h3');
    heading.textContent = window.t('Test attempt {index} · Score: {score}%', { index: attemptIndex + 1, score: attempt.score });
    section.append(heading);
    (attempt.review || []).forEach((item, index) => {
      const row = document.createElement('div');
      if (attempt.mode === 'socratic') {
        row.className = 'socratic-history';
        row.append(
          socraticMessage(window.t('Tutor · Question {index}', { index: index + 1 }), item.question, 'tutor'),
          socraticMessage(window.t('You'), item.answer, 'learner'),
          socraticMessage(window.t('Tutor · Follow-up'), item.probe, 'tutor'),
          socraticMessage(window.t('You · Reflection'), item.reflection, 'learner'),
          socraticMessage(window.t('Score · {score}%', { score: item.score }), item.feedback, 'score'),
        );
        section.append(row);
        return;
      }
      row.className = 'quiz-review-row';
      const question = item.question ? `${item.question} ` : '';
      appendMarkdown(row, `${index + 1}. ${question}${window.t('Your answer: {selected} · Correct: {answer}', { selected: item.selected, answer: item.answer })}. ${item.explanation}`);
      section.append(row);
    });
    parent.append(section);
  });
}

function appendNextAtomButton(parent, atom) {
  if (!atom.lesson && atom.status !== 'complete') return;
  const index = roadmap?.atoms.findIndex(item => item.node_id === atom.node_id) ?? -1;
  const next = index < 0 ? null : roadmap.atoms.slice(index + 1).find(item => !item.locked && item.status !== 'complete');
  if (next) parent.append(courseButton(window.t('Next atom: {title}', { title: next.title }), () => selectAtom(next.node_id), true));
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
  fullListButton.textContent = showAtomList ? window.t('Back to atoms') : window.t('Full list');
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
    ? window.t('Course progress · Onboarding') : window.t('Atom {index} of {count}', { index: currentIndex + 1, count: atoms.length });
  if (onboardingNode) {
    const onboarding = document.createElement('button');
    onboarding.type = 'button';
    onboarding.className = 'atom-stop onboarding-stop current';
    onboarding.textContent = window.t('Onboarding');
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
      button.dir = 'auto';
      button.title = atom.objective ? `${atom.title} — ${atom.objective}` : atom.title;
      button.setAttribute('aria-current', 'false');
      button.disabled = courseBusy || atom.locked;
      button.addEventListener('click', () => selectAtom(atom.node_id));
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
    button.dir = 'auto';
    button.title = atom.objective ? `${atom.title} — ${atom.objective}` : atom.title;
    button.setAttribute('aria-current', index === currentIndex ? 'step' : 'false');
    button.disabled = courseBusy || atom.locked;
    button.addEventListener('click', () => selectAtom(atom.node_id));
    atomStrip.append(button);
  }
}

function renderAtomFullList(atoms) {
  atomFullList.replaceChildren();
  const heading = document.createElement('div'); heading.className = 'atom-list-heading';
  const title = document.createElement('h3'); title.textContent = window.t('All course atoms');
  const back = document.createElement('button'); back.type = 'button'; back.textContent = window.t('Back to current atom');
  back.addEventListener('click', () => { showAtomList = false; renderCourse(); });
  heading.append(title, back); atomFullList.append(heading);
  const list = document.createElement('div'); list.className = 'atom-list-cards';
  atoms.forEach((atom, index) => {
    const card = document.createElement('article'); card.className = `atom-list-card${atom.node_id === selectedAtomId ? ' selected' : ''}`;
    const name = document.createElement('h4'); name.textContent = `${index + 1}. ${atom.title}`;
    const objective = document.createElement('p'); objective.className = 'atom-list-objective';
    objective.textContent = atom.objective || window.t('No learning objective is available.');
    const detailsButton = document.createElement('button'); detailsButton.type = 'button';
    const isComplete = atom.status === 'complete';
    detailsButton.className = `atom-details-toggle${isComplete ? ' complete' : ''}`; detailsButton.textContent = window.t('Show more');
    detailsButton.setAttribute('aria-expanded', 'false');
    const metadata = document.createElement('dl'); metadata.className = 'atom-metadata';
    const listValue = (value, fallback = '—') => Array.isArray(value)
      ? (value.length ? value.map(item => item && typeof item === 'object' ? item.title || item.name || item.id || JSON.stringify(item) : item).join(', ') : fallback)
      : value == null || value === '' ? fallback : String(value);
    const misconceptionValue = Array.isArray(atom.misconceptions)
      ? atom.misconceptions.map(item => item && typeof item === 'object' ? item.description || item.title || JSON.stringify(item) : item).join('; ')
      : listValue(atom.misconceptions);
    const values = [
      [window.t('Status'), window.t((atom.status || 'not_started').replaceAll('_', ' '))],
      [window.t('Topic'), atom.chapter || '—'],
      [window.t('Type'), atom.type || '—'],
      [window.t('Estimated time'), atom.estimated_time_min ? window.t('{minutes} min', { minutes: atom.estimated_time_min }) : '—'],
      [window.t('Difficulty'), atom.difficulty_weight ?? '—'],
      [window.t('Attempts'), atom.attempts ?? 0],
      [window.t('Score'), atom.score == null ? '—' : `${atom.score}%`],
      [window.t('Prerequisites'), listValue(atom.prerequisites, window.t('None listed'))],
      [window.t('Leads to'), listValue(atom.dependents, window.t('None listed'))],
      [window.t('Source chunks'), listValue(atom.source_chunk_ids)],
      [window.t('Common misconceptions'), misconceptionValue],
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
      detailsButton.textContent = expanded ? window.t('Show less') : window.t('Show more');
      detailsButton.setAttribute('aria-expanded', String(expanded));
    });
    const open = document.createElement('button'); open.type = 'button';
    open.className = `open-atom${isComplete ? ' complete' : ''}`;
    open.textContent = atom.node_id === selectedAtomId ? window.t('Return to this atom') : window.t('Open this atom');
    open.disabled = courseBusy || atom.locked;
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
    notice.textContent = window.t('Could not start the course: {message}', { message: error.message });
    errorNotification(notice.textContent);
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
  courseNotification(window.t('You chose to skip the opening quiz. The course is starting.'));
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
  agentMessages.hidden = false;
  agentForm.hidden = false;
  updateProcessButton();
  processButton.disabled = !selected || selected.sourceUnavailable || selected.state === 'Processing' || !selected.file.name.toLowerCase().endsWith('.pdf');
  if (chat.progress) { resetProgressLog(); showProgress(chat.progress); }
  else progressBox.hidden = true;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  renderCourse();
  renderFiles();
  renderGraphPreview();
  renderRoadmapPreview();
  if (window.lmsShell?.getView?.() === 'graph') loadGraph(true);
  scheduleOutline(chat);
  maybeStartOnboarding();
  window.lmsShell?.onActiveChatChanged?.();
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
  agentMessages.hidden = false;
  agentForm.hidden = false;
  renderSelectedFileName();
  updateProcessButton();
  processButton.disabled = true;
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  renderCourse();
  renderFiles();
  window.lmsShell?.onActiveChatChanged?.();
  return chats[0];
}

function renderSelectedFileName() {
  selectedFileName.textContent = selected?.file?.name || '';
  selectedFileName.hidden = !selected?.file?.name;
}

function renderDocumentOptions() {
  const current = activeChat()?.documentId || '';
  agentDocument.replaceChildren(new Option(window.t('Choose a document'), ''));
  for (const doc of savedDocs) agentDocument.add(new Option(doc.name, doc.id));
  agentDocument.value = current;
  const graphSelect = document.getElementById('graph-document');
  if (graphSelect) {
    graphSelect.replaceChildren(new Option(window.t('Choose a document'), ''));
    for (const doc of savedDocs) graphSelect.add(new Option(doc.name, doc.id));
    graphSelect.value = current;
  }
  agentSend.disabled = !current || pendingChats.has(activeChat()?.id);
}

document.addEventListener('DOMContentLoaded', () => {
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
});
helpToggle.addEventListener('click', () => {
  window.lmsShell?.openChat?.();
});

function modeLabel() {
  return window.t(outputMode.value === 'linear' ? 'reading path' : 'knowledge graph');
}

function updateProcessButton() {
  processButton.textContent = window.t(outputMode.value === 'linear' ? 'Build reading path' : 'Build knowledge graph');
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
  const key = JSON.stringify([window.uiLanguage, recent.map(entry => [entry.stage, entry.message])]);
  if (key === lastHistoryKey) return;
  lastHistoryKey = key;
  progressLog.replaceChildren(...recent.map(entry => {
    const row = document.createElement('li');
    if (entry.stage) {
      const stage = document.createElement('span');
      stage.className = 'log-stage';
      stage.textContent = window.t(entry.stage);
      row.append(stage);
    }
    const text = document.createElement('span');
    text.textContent = window.t(entry.message);
    row.append(text);
    return row;
  }));
  progressLog.scrollTop = progressLog.scrollHeight;
}

function resetProgressLog() {
  lastHistoryKey = '';
  progressLog.replaceChildren();
}

function showProgress({ stage, percent, message, messageVars, elapsedSeconds, history }) {
  progressBox.hidden = false;
  progressStage.textContent = window.t(stage || 'Processing');
  progressBar.value = Math.max(0, Math.min(100, Number(percent) || 0));
  progressPercent.textContent = `${Math.round(progressBar.value)}%`;
  const elapsed = Math.max(0, Number(elapsedSeconds) || 0);
  progressElapsed.textContent = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`;
  progressMessage.textContent = window.t(message || '', messageVars);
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
        const item = uploads.find(entry => entry.chatId === chatId);
        if (item && state.graphLogUrl && item.graphLogUrl !== state.graphLogUrl) {
          item.graphLogUrl = state.graphLogUrl;
          saveWorkspace();
          renderFiles();
        }
        if (activeChatId === chatId) {
          showProgress(state);
          if (state.resumed) notice.textContent = window.t('This file matches a previous upload. Resuming from its saved progress.');
        }
        if (state.status === 'complete' || state.status === 'failed') return;
      }
    } catch { /* the upload request will report a server disconnect */ }
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
}


function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function addFiles(files) {
  for (const file of files) {
    if (!file.name.toLowerCase().endsWith('.pdf') || file.size > 20 * 1024 * 1024) {
      notice.textContent = window.t('Choose a PDF file smaller than 20 MB.');
      errorNotification(notice.textContent);
      continue;
    }
    const chat = createChat(file.name, '');
    chat.courseName = file.name.replace(/\.pdf$/i, '');
    const item = { id: chat.id, file, result: null, state: 'Ready to process', chatId: chat.id };
    uploads.unshift(item);
    selected = item;
    storeFile(`${item.id}:source`, file).catch(error => { notice.textContent = window.t('Could not save {name}: {message}', { name: file.name, message: error.message }); errorNotification(notice.textContent); });
    item.uploadPromise = fetch(`/api/file?id=${encodeURIComponent(item.id)}&kind=source`, { method: 'POST', headers: {
      'Content-Type': 'application/pdf', 'X-File-Name': encodeURIComponent(file.name)
    }, body: file }).then(async response => {
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'Could not save the uploaded PDF.');
      item.sourceUrl = body.url;
      saveWorkspace();
      if (activeChatId === item.chatId) renderFiles();
    }).catch(error => { notice.textContent = window.t('Could not retain {name} on the server: {message}', { name: file.name, message: error.message }); errorNotification(notice.textContent); });
  }
  if (selected) courseName.value = selected.file.name.replace(/\.pdf$/i, '');
  saveChatView();
  renderSelectedFileName();
  processButton.disabled = !selected;
  notice.textContent = selected ? window.t('PDF selected. Build its {mode} when ready.', { mode: modeLabel() }) : notice.textContent;
  renderChats();
  renderFiles();
}

function libraryLabel(key, fallback) {
  return window.t ? window.t(key) : fallback;
}

function libraryDownloadLink(label, href, downloadName) {
  const link = document.createElement('a');
  link.className = 'download';
  link.href = href || '#';
  link.download = downloadName || '';
  link.textContent = label;
  return link;
}

function libraryOpenCourseButton(docId, chatId) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'download';
  button.textContent = libraryLabel('Open course', 'Open course');
  button.addEventListener('click', () => window.lmsShell?.openCourseForDocument?.(docId, chatId));
  return button;
}

function librarySourceAction(item) {
  if (!item.sourceUrl && !item.id) return null;
  const link = libraryDownloadLink(libraryLabel('Download original', 'Download original'), item.sourceUrl || '#', item.file?.name || '');
  if (!item.sourceUrl) {
    link.addEventListener('click', async event => {
      event.preventDefault();
      try {
        const source = await restoreFile(`${item.id}:source`);
        if (!source) throw new Error(libraryLabel('The saved original is missing from this browser.', 'The saved original is missing from this browser.'));
        const temporary = URL.createObjectURL(source);
        const tempLink = document.createElement('a');
        tempLink.href = temporary;
        tempLink.download = item.file?.name || 'document.pdf';
        tempLink.click();
        setTimeout(() => URL.revokeObjectURL(temporary), 60000);
      } catch (error) { notice.textContent = error.message; errorNotification(error.message); }
    });
  }
  return link;
}

function libraryDeletePdfAction(item) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'download';
  button.textContent = libraryLabel('Delete PDF', 'Delete PDF');
  button.disabled = item.state === 'Processing';
  button.addEventListener('click', async () => {
    if (!window.confirm(libraryLabel('Delete this original PDF? The course and generated resources will be kept.', 'Delete this original PDF? The course and generated resources will be kept.'))) return;
    button.disabled = true;
    try {
      if (item.uploadPromise) await item.uploadPromise;
      await deleteStoredFile(`${item.id}:source`);
      const response = await fetch(`/api/file?id=${encodeURIComponent(item.id)}&kind=source`, { method: 'DELETE' });
      if (!response.ok) throw new Error((await response.json()).error || libraryLabel('Could not delete the PDF.', 'Could not delete the PDF.'));
      const sourceUrl = item.sourceUrl;
      item.sourceUrl = '';
      item.sourceDeleted = true;
      item.sourceUnavailable = true;
      item.file = { name: item.file.name, size: item.file.size, type: item.file.type, lastModified: item.file.lastModified };
      for (const doc of savedDocs) {
        if (sourceUrl && doc.sourceUrl === sourceUrl) doc.sourceUrl = '';
      }
      if (selected === item) {
        updateProcessButton();
        processButton.disabled = true;
      }
      saveWorkspace();
      renderFiles();
      window.lmsShell?.onActiveChatChanged?.();
    } catch (error) {
      button.disabled = false;
      renderFiles();
      window.lmsShell?.onActiveChatChanged?.();
      errorNotification(error.message || libraryLabel('Could not delete the PDF.', 'Could not delete the PDF.'));
    }
  });
  return button;
}

function libraryResultAction(item, label = libraryLabel('Download', 'Download')) {
  if (!item.result) return null;
  const link = libraryDownloadLink(label, item.result.url || '#', item.result.name);
  if (!item.result.url) {
    const downloadSavedResult = async event => {
      event.preventDefault();
      try {
        const result = item.id && await restoreFile(`${item.id}:result`);
        if (!result) throw new Error(libraryLabel('The saved CSV is missing. Process the source file again.', 'The saved CSV is missing. Process the source file again.'));
        item.result.url = URL.createObjectURL(result);
        link.href = item.result.url;
        link.removeEventListener('click', downloadSavedResult);
        link.click();
      } catch (error) {
        item.resultUnavailable = true;
        notice.textContent = error.message;
        errorNotification(error.message);
        renderFiles();
      }
    };
    link.addEventListener('click', downloadSavedResult);
  }
  return link;
}

function libraryLogAction(url) {
  if (!url) return null;
  return libraryDownloadLink(libraryLabel('Download process log', 'Download process log'), url, 'graph-generation.txt');
}

function libraryProcessingAction(item) {
  if (item.sourceUnavailable || !['Ready to process', 'Processing', 'Paused', 'Interrupted — process again', 'Failed'].includes(item.state)) return null;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn';
  button.textContent = window.t({ 'Ready to process': 'Set up', Processing: 'Pause' }[item.state] || 'Resume');
  button.addEventListener('click', async () => {
    if (item.state === 'Processing') {
      button.disabled = true;
      try {
        const response = await fetch(`/api/process/pause?id=${encodeURIComponent(item.jobId || '')}`, { method: 'POST' });
        const body = await response.json();
        if (!response.ok) throw new Error(body.error);
      } catch (error) { button.disabled = false; errorNotification(error.message); }
      return;
    }
    activateChat(item.chatId);
    window.lmsShell?.openCreate?.();
    if (item.state !== 'Ready to process') processButton.click();
  });
  return button;
}

function libraryGraphAction(docId, chatId) {
  if (!docId) return null;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn';
  button.textContent = window.t('Knowledge graph');
  button.addEventListener('click', () => window.lmsShell?.openGraph?.(docId, chatId));
  return button;
}

function libraryRow({ name, iconText, meta, state, category, actions = [], more = [] }) {
  const row = document.createElement('div');
  row.className = 'file-row library-item';
  row.dataset.category = category;
  row.dataset.search = `${name} ${meta} ${state || ''}`;
  const icon = document.createElement('span');
  icon.className = 'file-icon';
  icon.textContent = iconText;
  const info = document.createElement('div');
  info.className = 'file-info';
  const nameNode = document.createElement('div');
  nameNode.className = 'file-name';
  nameNode.textContent = name;
  nameNode.title = name;
  const metaNode = document.createElement('div');
  metaNode.className = 'file-meta';
  metaNode.textContent = meta;
  info.append(nameNode, metaNode);
  row.append(icon, info);
  if (state) {
    const stateNode = document.createElement('span');
    stateNode.className = 'file-state';
    stateNode.textContent = window.t ? window.t(state) : state;
    info.append(stateNode);
  }
  const actionWrap = document.createElement('div');
  actionWrap.className = 'file-actions';
  for (const action of actions) if (action) actionWrap.append(action);
  if (actionWrap.childElementCount) row.append(actionWrap);
  const secondary = more.filter(Boolean);
  if (secondary.length) {
    const details = document.createElement('details');
    details.className = 'file-more';
    const summary = document.createElement('summary');
    summary.textContent = libraryLabel('File actions', 'File actions');
    const links = document.createElement('div');
    links.className = 'file-actions';
    links.append(...secondary);
    details.append(summary, links);
    row.append(details);
  }
  return row;
}

function renderFiles() {
  const uploadsList = Array.isArray(uploads) ? uploads : [];
  const docsList = Array.isArray(savedDocs) ? savedDocs : [];
  const chatsList = Array.isArray(chats) ? chats : [];
  const representedDocs = new Set();
  const addedReports = new Set();
  const rows = [];
  const addReport = (url, meta) => {
    if (!url || addedReports.has(url)) return;
    addedReports.add(url);
    rows.push(libraryRow({
      name: 'quiz.md',
      iconText: 'MD',
      meta,
      category: 'generated',
      actions: [libraryDownloadLink(libraryLabel('Download', 'Download'), url, 'quiz.md')],
    }));
  };
  for (const item of uploadsList) {
    const chat = chatsList.find(entry => entry.id === item.chatId) || null;
    const docId = item.result?.documentId || '';
    const hasPdf = Boolean(!item.sourceDeleted && item.file?.name?.toLowerCase().endsWith('.pdf'));
    if (docId) representedDocs.add(docId);
    if (hasPdf || item.result) {
      const linear = item.result?.mode === 'linear';
      const state = item.sourceUnavailable && !item.result ? 'Source file unavailable'
        : item.resultUnavailable ? 'Result file unavailable'
          : ['Ready to download', 'Graph imported', 'Ready to process'].includes(item.state) ? '' : item.state;
      rows.push(libraryRow({
        name: item.file?.name || item.result?.name || libraryLabel('Document', 'Document'),
        iconText: hasPdf ? 'PDF' : 'CSV',
        meta: hasPdf
          ? `${window.t(chat?.documentKind === 'lecture_notes' ? 'Lecture notes' : 'Textbook')} · ${formatSize(item.file.size || 0)}`
          : window.t(linear ? 'Linear reading path' : 'Knowledge graph'),
        state,
        category: [hasPdf && 'pdf', item.result && 'processed'].filter(Boolean).join(' '),
        actions: [hasPdf && libraryProcessingAction(item), docId && libraryOpenCourseButton(docId, item.chatId), !linear && libraryGraphAction(docId, item.chatId)],
        more: [!item.sourceDeleted && !item.sourceUnavailable && librarySourceAction(item), libraryResultAction(item), libraryLogAction(item.graphLogUrl), hasPdf && libraryDeletePdfAction(item)],
      }));
    }
    addReport(item.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
  }
  for (const doc of docsList) {
    if (!representedDocs.has(doc.id)) {
      const isGraph = Boolean(doc.graphDownloadUrl);
      const linear = doc.mode === 'linear';
      const more = [
        doc.sourceUrl ? libraryDownloadLink(libraryLabel('Download original', 'Download original'), doc.sourceUrl, doc.name) : null,
        doc.graphDownloadUrl ? libraryDownloadLink(libraryLabel('Download', 'Download'), doc.graphDownloadUrl, 'imported-graph.csv') : null,
        libraryLogAction(doc.graphLogUrl),
      ];
      rows.push(libraryRow({
        name: doc.name || libraryLabel('Document', 'Document'),
        iconText: isGraph ? 'CSV' : 'PDF',
        meta: window.t(linear ? 'Linear reading path' : 'Knowledge graph'),
        category: 'processed',
        actions: [libraryOpenCourseButton(doc.id, ''), !linear && libraryGraphAction(doc.id, '')],
        more,
      }));
      representedDocs.add(doc.id);
    }
    addReport(doc.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
  }
  for (const chat of chatsList) {
    addReport(chat.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
    addReport(chat.finalQuizReport, libraryLabel('Final course assessment', 'Final course assessment'));
  }
  const total = rows.length;
  count.textContent = window.t ? window.t('{count} files', { count: total }) : `${total} ${total === 1 ? 'file' : 'files'}`;
  fileList.replaceChildren(...rows);
  if (!total) {
    const empty = document.createElement('div');
    empty.className = 'empty-state library-empty';
    empty.textContent = libraryLabel('Your library is empty', 'Your library is empty');
    fileList.append(empty);
  }
  window.lmsShell?.applyLibraryFilter?.();
}

