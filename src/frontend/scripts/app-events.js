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
  window.lmsShell?.onActiveChatChanged?.();
}
window.selectDocumentForActiveChat = selectDocumentForActiveChat;
agentDocument.addEventListener('change', () => selectDocumentForActiveChat(agentDocument.value));

document.getElementById('chat-clear').addEventListener('click', () => {
  const chat = activeChat();
  if (!chat || pendingChats.has(chat.id) || !chat.messages?.length) return;
  if (!window.confirm(window.t('Clear this conversation’s messages? Course progress will be kept.'))) return;
  chat.messages = [];
  chat.draft = '';
  agentInput.value = '';
  saveWorkspace();
  renderChats();
  renderAgentMessages();
  window.lmsShell?.onActiveChatChanged?.();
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
      courseNotification(window.t('Learning scope updated: {included} atoms included; {excluded} marked outside your scope.', { included: scoped.atoms.length, excluded: scoped.excluded_atoms?.length || 0 }));
      if (activeChatId === chat.id) {
        renderCourse(); renderRoadmap(); renderRoadmapPreview();
        if (window.lmsShell?.getView?.() === 'graph') loadGraph(true);
        else renderGraphPreview();
      }
    }
  } catch (error) {
    chat.messages.push({ role: 'assistant', content: window.t('Could not get an answer: {message}', { message: error.message }) });
    errorNotification(window.t('Could not get an answer: {message}', { message: error.message }));
  } finally {
    pendingChats.delete(chat.id);
    saveWorkspace();
    if (activeChatId === chat.id) renderAgentMessages();
    window.lmsShell?.onActiveChatChanged?.();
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
    const empty = document.createElement('div'); empty.className = 'empty-state'; empty.textContent = window.t('Choose a processed document in the agent chat first.');
    content.replaceChildren(empty);
    caption.textContent = window.t('Select a processed document to inspect its topics and prerequisites.');
    return;
  }
  const key = chat.documentId;
  let graph = roadmap?.document_id === chat.documentId && roadmap?.onboarding?.status === 'complete'
    ? graphFromRoadmap(roadmap) : graphCache.get(key);
  if (!graph) {
    if (graphLoads.has(key)) return;
    graphLoads.add(key);
    caption.textContent = window.t('Loading graph topics…');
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
      errorNotification(error.message);
      caption.textContent = showErrors ? window.t(error.message) : window.t('The graph could not be loaded.');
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
    caption.textContent = selectedTopic ? window.t('{title} · {count} related links', { title: selectedTopic.title, count: edges.length })
      : window.t('{course} · {topicCount} topics · {linkCount} prerequisite links', { course: graph.course || window.t('Course'), topicCount: graph.topics.length, linkCount: edges.length });
    const list = document.createElement('div');
    list.className = 'graph-topic-list';
    if (selectedTopic) {
      list.append(courseButton('Back to topic names', () => renderGraphPreview()));
      if (!excludedById.has(selectedTopic.node_id)) {
        list.append(courseButton('Open this atom in the course', () => {
          selectAtom(selectedTopic.node_id);
          window.lmsShell?.setView?.('course');
          saveChatView();
        }, true));
      }
    }
    for (const topic of selectedTopic ? [selectedTopic] : graph.topics) {
      const row = document.createElement('article');
      const exclusion = excludedById.get(topic.node_id);
      row.className = `graph-topic${exclusion ? ' excluded' : ''}`;
      if (!selectedTopic) {
        row.classList.add('graph-topic-selectable');
        row.setAttribute('role', 'button');
        row.setAttribute('tabindex', '0');
        row.setAttribute('aria-label', topic.title || window.t('Untitled topic'));
        const openTopic = () => loadGraph(true, topic.node_id);
        row.addEventListener('click', openTopic);
        row.addEventListener('keydown', event => {
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          openTopic();
        });
      }
      const title = document.createElement('strong');
      title.textContent = topic.title || window.t('Untitled topic');
      const objective = document.createElement('p');
      objective.textContent = topic.learning_objective || topic.topic || '';
      row.append(title, objective);
      if (exclusion) {
        const badge = document.createElement('span');
        badge.className = 'scope-badge';
        badge.textContent = window.t('This atom is not needed');
        badge.title = exclusion.reason || window.t('Outside the learner’s requested scope.');
        row.append(badge);
      }
      list.append(row);
    }
    if (edges.length) {
      const heading = document.createElement('h3');
      heading.className = 'graph-edge-heading';
      heading.textContent = window.t('Prerequisites');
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
    errorNotification(error.message);
    renderGraphPreview();
    caption.textContent = showErrors ? window.t(error.message) : window.t('Graph is not available yet.');
  }
}

document.getElementById('files-toggle').addEventListener('click', event => {
  event.currentTarget.setAttribute('aria-expanded', 'true');
  window.lmsShell?.openLibrary?.();
});
document.getElementById('graph-toggle').addEventListener('click', event => {
  event.currentTarget.setAttribute('aria-expanded', 'true');
  if (activeChat()?.documentId) loadGraph(true);
  window.lmsShell?.openGraph?.();
});
document.getElementById('roadmap-toggle').addEventListener('click', event => {
  event.currentTarget.setAttribute('aria-expanded', 'true');
  if (roadmap) renderRoadmap();
  else renderRoadmapPreview();
  scheduleOutline(activeChat());
  if (window.lmsShell?.getView?.() !== 'course') window.lmsShell?.setView?.('course');
  window.lmsShell?.toggleContext?.();
});
