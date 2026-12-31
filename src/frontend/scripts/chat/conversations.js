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
  const lesson = agentMessages.querySelector('.agent-lesson-message');
  agentMessages.replaceChildren();
  if (lesson) agentMessages.append(lesson);
  if (!chat || !chat.messages?.length) {
    if (!lesson) {
      const empty = document.createElement('div');
      empty.className = 'agent-empty';
      empty.textContent = chat?.documentId ? window.t('Ask a question about this document.') : window.t('Select a processed document, then send a question.');
      agentMessages.append(empty);
    }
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

