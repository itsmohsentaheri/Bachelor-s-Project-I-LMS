document.getElementById('new-chat').addEventListener('click', () => {
  createChat('New chat');
  selected = null;
  renderSelectedFileName();
  courseName.value = '';
  processButton.disabled = true;
  window.lmsShell?.setView?.('chat', { focus: 'agent-input' });
});

function selectDocumentForActiveChat(value) {
  const chat = activeChat();
  if (!chat) return;
  if (chat.documentId && chat.documentId !== (value || '')) {
    void loadAgentHistory(chat);
    chat.messages = [];
    chat.lessonMessageOffset = 0;
    chat.lessonContentPosition = null;
    chat.draft = '';
    agentInput.value = '';
  }
  chat.documentId = value || '';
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
  void loadAgentHistory(chat);
  window.lmsShell?.onActiveChatChanged?.();
}
window.selectDocumentForActiveChat = selectDocumentForActiveChat;
agentDocument.addEventListener('change', () => selectDocumentForActiveChat(agentDocument.value));

document.getElementById('chat-clear').addEventListener('click', async () => {
  const chat = activeChat();
  if (!chat || pendingChats.has(chat.id) || !chat.messages?.length) return;
  if (!window.confirm(window.t('Clear this conversation’s messages? Course progress will be kept.'))) return;
  const documentId = chat.documentId;
  if (documentId) {
    try {
      const response = await fetch('/api/agent/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'clear_chat_history', chat_id: chat.id, document_id: documentId }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || 'Could not clear conversation.');
    } catch (error) { errorNotification(window.t('Could not clear conversation: {message}', { message: error.message })); return; }
  }
  if (chat.documentId !== documentId) return;
  chat.messages = [];
  chat.lessonMessageOffset = 0;
  chat.lessonContentPosition = null;
  chat.draft = '';
  if (activeChatId === chat.id) agentInput.value = '';
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  window.lmsShell?.onActiveChatChanged?.();
});

agentForm.addEventListener('submit', async event => {
  event.preventDefault();
  const chat = activeChat();
  let text = agentInput.value.trim();
  if (!text || !chat || !chat.documentId || pendingChats.has(chat.id) || agentSend.disabled) return;
  const draft = text;
  const documentId = chat.documentId;
  const help = window.lmsShell?.getView?.() === 'course' && !document.getElementById('course-chat-slot')?.hidden
    && window.courseHelpContext?.chatId === chat.id && window.courseHelpContext?.documentId === chat.documentId ? window.courseHelpContext : null;
  const nodeId = help?.nodeId || selectedAtomId;
  const atomIndex = help ? roadmap?.atoms?.findIndex(atom => atom.node_id === nodeId) : -1;
  if (atomIndex >= 0) text = `$${atomIndex + 1} ${text}`;
  const unitId = roadmap?.atoms?.find(atom => atom.node_id === nodeId)?.unit_id || selectedUnitId;
  const historyReady = loadAgentHistory(chat);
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
  const messages = document.getElementById('agent-messages');
  if (messages) messages.scrollTop = messages.scrollHeight;
  agentSend.disabled = true;
  try {
    if (await historyReady === false || chat.documentId !== documentId) throw new Error('Could not load conversation.');
    const response = await fetch('/api/agent/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: chat.id, document_id: documentId, messages: [{ role: 'user', content: text }], message_id: crypto.randomUUID(), language: window.uiLanguage || 'en',
        node_id: nodeId || undefined, unit_id: unitId || undefined })
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'The agent request failed.');
    if (chat.documentId !== documentId) return;
    chat.messages.push({ role: 'assistant', content: body.reply || 'The agent returned an empty response.' });
    if (body.course_action?.action === 'unit_test' && body.course_action.unit_id === unitId &&
        body.course_action.node_id === nodeId) {
      if (activeChatId === chat.id && selectedAtomId === nodeId && !courseBusy) {
        renderAgentMessages();
        await courseAction('unit_test', { unit_id: unitId });
      } else {
        errorNotification(window.t('Select the unit again and ask to start its test.'));
      }
    }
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
      courseNotification(window.t('Learning scope updated: {included} atoms included; {excluded} marked outside your scope.', { included: scoped.atoms.length, excluded: scoped.excluded_atoms?.length || 0 }));
      if (activeChatId === chat.id) {
        renderCourse(); renderRoadmap(); renderRoadmapPreview();
        if (window.lmsShell?.getView?.() === 'graph') loadGraph(true);
        else renderGraphPreview();
      }
    }
  } catch (error) {
    if (chat.documentId === documentId) {
      chat.messages.push({ role: 'assistant', content: window.t('Could not get an answer: {message}', { message: error.message }) });
      if (!chat.draft) {
        chat.draft = draft;
        if (activeChatId === chat.id && !agentInput.value) agentInput.value = draft;
      }
    }
    errorNotification(window.t('Could not get an answer: {message}', { message: error.message }));
  } finally {
    pendingChats.delete(chat.id);
    saveWorkspace();
    if (activeChatId === chat.id) renderAgentMessages();
    if (chat.documentId) void loadAgentHistory(chat);
    window.lmsShell?.onActiveChatChanged?.();
  }
});

const latestReply = document.getElementById('latest-reply');
if (latestReply) {
  agentMessages.addEventListener('scroll', () => {
    latestReply.hidden = agentMessages.scrollHeight - agentMessages.clientHeight - agentMessages.scrollTop < 80;
  });
  latestReply.addEventListener('click', () => {
    agentMessages.scrollTop = agentMessages.scrollHeight;
    agentInput.focus();
  });
}

agentInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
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
  return window.knowledgeGraph.load(showErrors, selectedNodeId);
}

document.getElementById('files-toggle').addEventListener('click', () => {
  window.lmsShell?.openCourseFiles?.();
});
document.getElementById('graph-toggle').addEventListener('click', () => {
  const shell = window.lmsShell;
  if (['course', 'chat'].includes(shell?.getView())) shell.openLearningGraph();
  else shell?.openGraph();
});
document.getElementById('roadmap-toggle')?.addEventListener('click', () => {
  window.lmsShell?.toggleOutline?.();
});
