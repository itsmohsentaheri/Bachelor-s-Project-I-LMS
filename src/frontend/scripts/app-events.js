document.getElementById('new-chat').addEventListener('click', () => {
  createChat(t('New chat'));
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
  if (doc && (!chat.title || chat.title === t('New chat'))) chat.title = doc.name;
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
  if (chat.title === t('New chat')) chat.title = text.slice(0, 42);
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
    if (!response.ok) throw new Error(body.error || t('The agent request failed.'));
    chat.messages.push({ role: 'assistant', content: body.reply || t('The agent returned an empty response.') });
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
      courseNotification(t('Learning scope updated: {included} atoms included; {excluded} marked outside your scope.', { included: scoped.atoms.length, excluded: scoped.excluded_atoms?.length || 0 }));
      if (activeChatId === chat.id) {
        renderCourse(); renderRoadmap(); renderRoadmapPreview();
        if (!graphPanel.hidden) loadGraph(true);
        else renderGraphPreview();
      }
    }
  } catch (error) {
    chat.messages.push({ role: 'assistant', content: t('Could not get an answer: {message}', { message: error.message }) });
    errorNotification(t('Could not get an answer: {message}', { message: error.message }));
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
    const chooseFirst = document.createElement('div');
    chooseFirst.className = 'empty-state';
    chooseFirst.textContent = t('Choose a processed document in the agent chat first.');
    content.replaceChildren(chooseFirst);
    caption.textContent = t('Select a processed document to inspect its topics and prerequisites.');
    return;
  }
  const key = chat.documentId;
  let graph = roadmap?.document_id === chat.documentId && roadmap?.onboarding?.status === 'complete'
    ? graphFromRoadmap(roadmap) : graphCache.get(key);
  if (!graph) {
    if (graphLoads.has(key)) return;
    graphLoads.add(key);
    caption.textContent = t('Loading graph topics…');
    content.replaceChildren(loadingState(t('Loading graph topics…')));
    try {
      const response = await fetch('/api/agent/graph', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_id: chat.documentId }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || t('The graph request failed.'));
      graph = body.graph;
      if (!graph || !Array.isArray(graph.topics)) throw new Error(t('The graph response did not contain any topics.'));
      graphCache.set(key, graph);
    } catch (error) {
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
      errorNotification(error.message);
      caption.textContent = showErrors ? error.message : t('The graph could not be loaded.');
      const retry = courseButton(t('Retry'), () => loadGraph(true, selectedNodeId));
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
    caption.textContent = selectedTopic
      ? t('{title} · {count} related links', { title: selectedTopic.title, count: edges.length })
      : t('{course} · {topicCount} topics · {linkCount} prerequisite links', { course: graph.course || t('Course'), topicCount: graph.topics.length, linkCount: edges.length });
    const list = document.createElement('div');
    list.className = 'graph-topic-list';
    if (selectedTopic) {
      list.append(courseButton(t('Back to topic names'), () => renderGraphPreview()));
      if (!excludedById.has(selectedTopic.node_id)) {
        list.append(courseButton(t('Open this atom in the course'), () => {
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
      title.textContent = topic.title || t('Untitled topic');
      const objective = document.createElement('p');
      objective.textContent = topic.learning_objective || topic.topic || '';
      row.append(title, objective);
      if (exclusion) {
        const badge = document.createElement('span');
        badge.className = 'scope-badge';
        badge.textContent = t('This atom is not needed');
        badge.title = exclusion.reason || t('Outside the learner’s requested scope.');
        row.append(badge);
      }
      list.append(row);
    }
    if (edges.length) {
      const heading = document.createElement('h3');
      heading.className = 'graph-edge-heading';
      heading.textContent = t('Prerequisites');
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
    caption.textContent = showErrors ? error.message : t('Graph is not available yet.');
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


// Re-render the dynamic interface when the UI language changes so every
// generated label follows the selected language.
document.addEventListener('uilanguagechange', () => {
  renderChats();
  renderAgentMessages();
  helpToggle.textContent = agentMessages.hidden ? t('Need help? Open chat') : t('Close chat');
  updateProcessButton();
  renderDocumentOptions();
  renderCourse();
  renderFiles();
  if (!graphPanel.hidden) renderGraphPreview();
  if (!roadmapPanel.hidden) renderRoadmapPreview();
});

// Floating panel close buttons mirror their topbar toggles.
for (const button of document.querySelectorAll('.panel-close')) {
  button.addEventListener('click', () => {
    const toggle = document.getElementById(`${button.dataset.closePanel}-toggle`);
    if (toggle) toggle.click();
  });
}
