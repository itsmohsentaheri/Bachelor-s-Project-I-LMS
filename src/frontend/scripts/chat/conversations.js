function activeChat() { return chats.find(chat => chat.id === activeChatId) || null; }

const agentHistoryLoads = new Map();
const agentHistorySynced = new Set();

function loadAgentHistory(chat) {
  if (!chat?.documentId) return;
  const documentId = chat.documentId;
  const key = `${chat.id}:${documentId}`;
  if (agentHistoryLoads.has(key)) return agentHistoryLoads.get(key);
  const load = loadAgentHistorySnapshot(chat, documentId).finally(() => agentHistoryLoads.delete(key));
  agentHistoryLoads.set(key, load);
  return load;
}

async function loadAgentHistorySnapshot(chat, documentId) {
  const snapshot = JSON.stringify(chat.messages || []);
  const key = `${chat.id}:${documentId}`;
  try {
    const legacy = (agentHistorySynced.has(key) ? [] : (chat.messages || [])).filter(message => message.kind !== 'course_lesson' &&
      ['user', 'assistant'].includes(message.role) && typeof message.content === 'string' && message.content.trim())
      .map(message => ({ role: message.role, content: message.content.slice(0, 6000) }));
    let offset = 0, body;
    do {
      const batch = [];
      let size = 0;
      while (offset + batch.length < legacy.length) {
        const message = legacy[offset + batch.length];
        const bytes = new Blob([JSON.stringify(message)]).size + 1;
        if (batch.length && size + bytes > 64000) break;
        batch.push(message); size += bytes;
      }
      const response = await fetch('/api/agent/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'chat_history', chat_id: chat.id, document_id: documentId,
          legacy_import: true, legacy_offset: offset, legacy_final: offset + batch.length === legacy.length, messages: batch }),
      });
      body = await response.json();
      if (!response.ok || !Array.isArray(body.messages)) throw new Error(body.error || 'Could not load conversation.');
      offset += batch.length;
    } while (body.importing && offset < legacy.length);
    if (body.importing) throw new Error('Could not finish importing conversation.');
    agentHistorySynced.add(key);
    if (chat.documentId !== documentId) return false;
    if (pendingChats.has(chat.id) || JSON.stringify(chat.messages || []) !== snapshot) return true;
    chat.messages = body.messages;
    saveWorkspace();
    if (activeChatId === chat.id) { renderChats(); renderAgentMessages(); }
    return true;
  } catch (error) {
    if (activeChatId === chat.id) errorNotification(window.t('Could not load conversation: {message}', { message: error.message }));
    return false;
  }
}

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
  const scope = [chat?.id, chat?.documentId, window.lmsShell?.getView?.()].join(':');
  const previousTop = agentMessages.scrollTop;
  const wasNearBottom = agentMessages.dataset.scope !== scope || agentMessages.scrollHeight - previousTop - agentMessages.clientHeight < 80;
  const arriving = agentMessages.dataset.scope === scope && chat?.messages?.length > Number(agentMessages.dataset.count);
  agentMessages.dataset.scope = scope;
  agentMessages.dataset.count = String(chat?.messages?.length || 0);
  const lesson = agentMessages.querySelector('.agent-lesson-message');
  const courseFollowups = [...agentMessages.querySelectorAll('.agent-course-followup')];
  const activeLesson = courseFollowups.map(bubble => bubble.firstElementChild)
    .find(item => item?.classList.contains('course-lesson-followup'));
  let activeLessonIndex = -1;
  if (activeLesson) {
    for (let index = (chat?.messages?.length || 0) - 1; index >= 0; index--) {
      const message = chat.messages[index];
      if (message.kind === 'course_lesson' && message.unit_id === activeLesson.dataset.unitId &&
          message.lesson_mode === activeLesson.dataset.lessonMode &&
          (message.lesson_mode !== 'interactive' || (message.session_id === activeLesson.dataset.sessionId &&
            String(message.section_index) === activeLesson.dataset.sectionIndex))) {
        activeLessonIndex = index;
        break;
      }
    }
  }
  const activeFeedback = new Map();
  for (const bubble of courseFollowups) {
    const item = bubble.firstElementChild;
    if (!item?.classList.contains('interactive-feedback')) continue;
    for (let index = (chat?.messages?.length || 0) - 1; index >= 0; index--) {
      const message = chat.messages[index];
      if (message.kind === 'interactive_feedback' && message.unit_id === item.dataset.unitId &&
          message.session_id === item.dataset.sessionId && String(message.section_index) === item.dataset.sectionIndex &&
          message.content === item.dataset.feedback) {
        activeFeedback.set(item, index);
        break;
      }
    }
  }
  agentMessages.replaceChildren();
  const visibleMessages = chat?.messages?.some(message => window.lmsShell?.getView?.() !== 'course' || !message.kind);
  if (!visibleMessages) {
    if (!lesson) {
      const empty = document.createElement('div');
      empty.className = 'agent-empty';
      empty.textContent = chat?.documentId ? window.t('Ask a question about this document.') : window.t('Select a processed document, then send a question.');
      if (chat?.documentId && window.lmsShell?.getView?.() === 'course') {
        empty.textContent = window.t('Ask about this lesson');
        for (const label of ['Explain in simpler terms', 'Show a worked example']) {
          const prompt = document.createElement('button');
          prompt.type = 'button';
          prompt.className = 'btn';
          prompt.textContent = window.t(label);
          prompt.addEventListener('click', () => {
            const input = document.getElementById('agent-input');
            input.setRangeText(prompt.textContent, input.selectionStart, input.selectionEnd, 'end');
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.focus();
          });
          empty.append(prompt);
        }
      }
      agentMessages.append(empty);
    }
  } else {
    for (const [index, message] of chat.messages.entries()) {
      if (window.lmsShell?.getView?.() === 'course' && message.kind) continue;
      if (index === activeLessonIndex || [...activeFeedback.values()].includes(index)) continue;
      const bubble = document.createElement('div');
      bubble.className = `agent-message ${message.role}`;
      bubble.dataset.chatMessageIndex = index;
      const content = document.createElement('div');
      if (message.kind === 'course_lesson' && message.lesson) {
        bubble.classList.add('agent-saved-lesson');
        const language = document.documentElement.lang, direction = document.documentElement.dir;
        renderSavedCourseLesson(content, message);
        document.documentElement.lang = language; document.documentElement.dir = direction;
      } else if (message.kind === 'unit_test_question' && message.question) {
        bubble.classList.add('agent-assessment-question');
        const block = document.createElement('fieldset'); block.className = 'course-chat-followup';
        if (message.question.origin) {
          const origin = document.createElement('div'); origin.className = 'quiz-origin';
          origin.textContent = window.t(message.question.origin === 'book' ? 'From the book' : 'Generated from the book text');
          block.append(origin);
        }
        const answers = Array(message.question_index + 1).fill('');
        answers[message.question_index] = message.selected || '';
        renderAssessmentQuestion(block, message.question, message.question_index, `completed-${message.assessment_id}`, answers);
        block.disabled = true;
        bubble.append(block);
      } else if (message.role === 'assistant') appendMarkdown(content, message.content);
      else { content.textContent = message.content; setTextDirection(content, message.content); }
      if (message.kind !== 'unit_test_question' || !message.question) bubble.append(content);
      if (['unit_test_result', 'interactive_unit_result'].includes(message.kind) && message.passed) {
        const chapter = (roadmap?.chapters || []).find(item => item.complete && !item.quiz_complete &&
          item.quiz_required !== false && chapterQuizResultIndex(chat, item) === index);
        if (!chapter?.quiz) {
          const next = document.createElement('button');
          next.type = 'button'; next.className = 'btn primary chat-completion-action chat-next-lesson';
          next.textContent = window.t(chapter ? 'Start chapter quiz' : 'Proceed to the next lesson');
          if (chapter) {
            next.classList.add('chat-chapter-quiz');
            next.disabled = courseBusy;
            next.addEventListener('click', () => {
              const unit = (chapter.units || []).find(item => item.unit_id === message.unit_id);
              const nodeId = message.node_id || unit?.atom_ids?.[0];
              if (nodeId && selectedAtomId !== nodeId && roadmap?.atoms?.some(atom => atom.node_id === nodeId)) selectAtom(nodeId);
              window.lmsShell?.setView?.('course');
              chapterAction('chapter_quiz', chapter.title);
            });
          } else next.addEventListener('click', () => {
            const units = (roadmap?.chapters || []).flatMap(chapter => chapter.units || []);
            const unit = units.find(item => item.unit_id === message.unit_id);
            const unitAtoms = unit?.atom_ids || [message.node_id];
            const indices = unitAtoms.map(id => roadmap?.atoms?.findIndex(atom => atom.node_id === id) ?? -1);
            const lastIndex = Math.max(-1, ...indices);
            const target = lastIndex < 0 ? null : roadmap.atoms.slice(lastIndex + 1).find(atom => atom.status !== 'complete');
            if (!target || target.locked) { courseNotification(window.t('No next lesson is available yet. Check your course progress.')); return; }
            chat.lessonMessageOffset = chat.messages.length;
            selectAtom(target.node_id);
            window.lmsShell?.setView?.('course');
            renderAgentMessages();
          });
          bubble.append(next);
        }
      }
      if (message.kind === 'chapter_test_result') {
        const chapters = roadmap?.chapters || [];
        const chapterIndex = chapters.findIndex(chapter => chapter.title === message.chapter_title);
        const nextChapter = chapterIndex < 0 ? null : chapters[chapterIndex + 1];
        const nodeId = nextChapter?.units?.[0]?.atom_ids?.[0] || nextChapter?.atom_ids?.[0];
        if (nodeId && nextChapter.unlocked !== false) {
          const next = document.createElement('button');
          next.type = 'button'; next.className = 'btn primary chat-completion-action chat-next-chapter';
          next.textContent = window.t('Start the first unit of the next chapter');
          next.addEventListener('click', () => {
            chat.lessonMessageOffset = chat.messages.length;
            selectAtom(nodeId);
            window.lmsShell?.setView?.('course');
            renderAgentMessages();
          });
          bubble.append(next);
        }
      }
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
  }
  placeLessonMessage(agentMessages, lesson, chat);
  for (const bubble of courseFollowups) {
    const item = bubble.firstElementChild;
    const position = chat?.lessonContentPosition;
    const offset = activeFeedback.has(item) ? activeFeedback.get(item)
      : item === activeLesson && activeLessonIndex >= 0 ? activeLessonIndex
      : position && position.unitId === item?.dataset.unitId ? position.offset : chat?.lessonMessageOffset;
    const next = (item?.classList.contains('course-lesson-followup') || activeFeedback.has(item)) && Number.isSafeInteger(offset)
      ? [...agentMessages.querySelectorAll('[data-chat-message-index]')].find(message => Number(message.dataset.chatMessageIndex) >= Math.max(0, offset)) : null;
    if (next) agentMessages.insertBefore(bubble, next);
    else agentMessages.append(bubble);
  }
  if (arriving) agentMessages.lastElementChild?.classList.add('arriving');
  agentMessages.scrollTop = wasNearBottom ? agentMessages.scrollHeight : previousTop;
  const latest = document.getElementById('latest-reply');
  if (latest) latest.hidden = wasNearBottom || agentMessages.scrollHeight <= previousTop + agentMessages.clientHeight + 80;
  agentDocument.value = chat?.documentId || '';
  agentSend.disabled = !chat?.documentId || pendingChats.has(chat.id);
  agentSend.textContent = window.t(pendingChats.has(chat?.id) ? 'Sending…' : 'Send');
  document.getElementById('agent-form')?.setAttribute('aria-busy', String(pendingChats.has(chat?.id)));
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
  void loadAgentHistory(chat);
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

