function renderGraphPreview() {
  if (window.lmsShell?.getView?.() === 'graph' && activeChat()?.documentId) {
    void loadGraph(false);
    return;
  }
  const chat = activeChat();
  const outline = cachedOutline(chat);
  const content = document.getElementById('graph-content');
  const caption = document.getElementById('graph-caption');
  content.replaceChildren();
  if (!chat?.documentId || !outline) {
    caption.textContent = chat?.documentId ? window.t('Preparing topic names…') : window.t('Select a processed document to inspect its topics.');
    if (chat?.outlineError) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = window.t(chat.outlineError);
      content.append(empty);
    } else if (chat?.documentId) content.append(loadingState('Loading graph topics…'));
    else {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = window.t('Choose a processed document first.');
      content.append(empty);
    }
    if (chat?.outlineError) content.append(courseButton('Retry', () => preloadRoadmap(chat, true)));
    return;
  }
  const visibleRoadmap = roadmap?.document_id === chat.documentId ? roadmap : null;
  const previewTopics = visibleRoadmap?.onboarding?.status === 'complete'
    ? graphFromRoadmap(visibleRoadmap).topics : outline.topics;
  const excludedById = new Map((visibleRoadmap?.excluded_atoms || []).map(atom => [atom.node_id, atom]));
  caption.textContent = window.t('{course} · {topicCount} topics · Select a topic for full details', { course: outline.course || window.t('Course'), topicCount: previewTopics.length });
  const list = document.createElement('div');
  list.className = 'graph-topic-list';
  for (const topic of previewTopics) {
    const button = document.createElement('button');
    const exclusion = excludedById.get(topic.node_id);
    button.type = 'button'; button.className = `graph-topic graph-preview-topic${exclusion ? ' excluded' : ''}`;
    const title = document.createElement('span'); title.textContent = topic.title; button.append(title);
    if (exclusion) {
      const badge = document.createElement('span'); badge.className = 'scope-badge';
      badge.textContent = window.t('This atom is not needed'); badge.title = exclusion.reason || '';
      button.append(badge);
    }
    button.addEventListener('click', () => loadGraph(true, topic.node_id));
    list.append(button);
  }
  content.append(list);
}

function renderRoadmapPreview() {
  const chat = activeChat();
  const outline = cachedOutline(chat);
  roadmapList.replaceChildren();
  if (!chat?.documentId || !outline) {
    roadmapCaption.textContent = chat?.outlineError ? window.t(chat.outlineError) : (chat?.documentId ? window.t('Loading topic names in the background…') : window.t('Choose a processed document to see its atoms.'));
    if (chat?.outlineError) roadmapList.append(courseButton('Retry', () => preloadRoadmap(chat, true)));
    else if (chat?.documentId) roadmapList.append(loadingState('Loading atom names…'));
    return;
  }
  roadmapCaption.textContent = window.t('{count} topics · Select a topic to load lessons and progress', { count: outline.topics.length });
  const openCourse = courseButton('Open full course', () => loadRoadmap());
  openCourse.className = 'btn';
  roadmapList.append(openCourse);
  const topics = new Map(outline.topics.map(topic => [topic.node_id, topic]));
  for (const chapter of outline.chapters) {
    const heading = document.createElement('div');
    heading.className = 'roadmap-chapter'; heading.textContent = chapter.title;
    roadmapList.append(heading);
    for (const atomId of chapter.atom_ids) {
      const topic = topics.get(atomId);
      if (!topic) continue;
      const button = courseButton(topic.title, async () => {
        selectedAtomId = atomId;
        await loadRoadmap();
        if (activeChatId === chat.id && roadmap) {
          window.lmsShell?.afterAtomNavigate?.();
          saveChatView();
        }
      });
      button.className = 'roadmap-atom';
      roadmapList.append(button);
    }
  }
}

function selectedTeachingLanguage() {
  return (roadmap?.chapters || []).flatMap(chapter => chapter.units || [])
    .find(unit => unit.unit_id === selectedUnitId)?.interactive?.language;
}

async function quizRequest(action, extra = {}) {
  const chat = activeChat();
  const language = typeof window !== 'undefined' ? window.uiLanguage || 'en' : 'en';
  const response = await fetch('/api/agent/quiz', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, chat_id: chat.id, document_id: chat.documentId, ...(language ? { language } : {}), ...extra }) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'The quiz request failed.');
  return body;
}

async function roadmapRequest(action, extra = {}, chat = activeChat()) {
  const language = ['interactive_answer', 'interactive_clarify', 'interactive_continue'].includes(action)
    ? {} : { language: typeof window !== 'undefined' ? window.uiLanguage || 'en' : 'en' };
  const response = await fetch('/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, chat_id: chat.id, document_id: chat.documentId, ...language, ...extra }) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'The roadmap request failed.');
  return body;
}

function rememberRoadmap(chat, result) {
  if (!chat?.documentId || !result) return;
  roadmapCache.set(roadmapKey(chat), result);
  if (result.document_id === chat.documentId && Array.isArray(result.atoms)) {
    const snapshot = { documentId: chat.documentId, done: result.atoms.filter(atom => atom.status === 'complete').length, total: result.atoms.length };
    const previous = chat.courseCompletion;
    if (previous?.documentId !== snapshot.documentId || previous.done !== snapshot.done || previous.total !== snapshot.total) {
      chat.courseCompletion = snapshot;
      saveWorkspace();
    }
  }
  if (activeChatId === chat.id && activeChat()?.documentId === chat.documentId) roadmap = result;
  window.lmsShell?.refreshCourseChrome?.();
}

async function preloadRoadmap(chat, force = false) {
  const documentId = chat?.documentId;
  const key = roadmapKey(chat);
  if (!key || (!force && roadmapCache.has(key)) || roadmapLoads.has(key)) return;
  roadmapCache.delete(key);
  roadmapLoads.add(key);
  if (activeChatId === chat.id && !activeQuiz) {
    courseView.replaceChildren(loadingState('Preparing the atom list…'));
    courseView.hidden = false;
  }
  try {
    const result = await roadmapRequest('roadmap', {}, chat);
    if (chat.documentId !== documentId || result.document_id !== documentId) return;
    rememberRoadmap(chat, result);
    chat.outline = {
      document_id: documentId,
      course: result.course,
      mode: result.mode,
      topics: result.atoms.map(atom => ({
        node_id: atom.node_id,
        title: atom.title,
        topic: atom.chapter || 'Course',
      })),
      chapters: (result.chapters || []).map(chapter => ({
        title: chapter.title,
        atom_ids: chapter.atom_ids || [],
      })),
    };
    chat.outlineError = '';
    chat.courseMode = result.mode;
    const selectedId = chat.selectedAtomId;
    if (!selectedId || !result.atoms.some(atom => atom.node_id === selectedId)) {
      chat.selectedAtomId = result.atoms.find(atom => atom.status !== 'complete' && !atom.locked)?.node_id
        || result.atoms.find(atom => !atom.locked)?.node_id || result.atoms[0]?.node_id || null;
    }
    saveWorkspace();
    if (activeChatId === chat.id) {
      selectedAtomId = chat.selectedAtomId;
      selectedUnitId = result.atoms.find(atom => atom.node_id === selectedAtomId)?.unit_id || null;
      renderRoadmap();
      renderCourse();
      renderAgentMessages();
      if (window.lmsShell?.getView?.() === 'graph') loadGraph(false);
      renderRoadmapPreview();
      maybeStartOnboarding();
    }
  } catch (error) {
    if (chat.documentId === documentId) chat.outlineError = error.message;
    if (activeChatId === chat.id && chat.documentId === documentId && !activeQuiz) {
      errorNotification(window.t('The atom list could not be preloaded: {message}', { message: error.message }));
      courseView.replaceChildren();
      const message = document.createElement('span');
      message.textContent = window.t('The atom list could not be preloaded: {message}', { message: error.message });
      const status = loadingState('');
      status.classList.add('inline-loading-error');
      status.replaceChildren(message, courseButton('Retry loading atoms', () => preloadRoadmap(chat, true)));
      courseView.append(status);
      if (window.lmsShell?.getView?.() === 'graph') renderGraphPreview();
      renderRoadmapPreview();
    }
  } finally {
    roadmapLoads.delete(key);
  }
}

function courseButton(label, action, primary = false) {
  const button = document.createElement('button');
  button.type = 'button'; button.textContent = window.t(label);
  if (primary) button.className = 'primary';
  button.disabled = courseBusy;
  button.addEventListener('click', action);
  return button;
}

async function loadRoadmap() {
  const chat = activeChat();
  if (!chat?.documentId) { roadmap = null; renderRoadmap(); renderCourse(); return; }
  const chatId = chat.id, documentId = chat.documentId;
  const key = roadmapKey(chat);
  if (roadmapCache.has(key)) {
    roadmap = roadmapCache.get(key);
    chat.courseMode = roadmap.mode;
    selectedAtomId = chat.selectedAtomId && roadmap.atoms.some(atom => atom.node_id === chat.selectedAtomId)
      ? chat.selectedAtomId : roadmap.atoms[0]?.node_id || null;
    selectedUnitId = roadmap.atoms.find(atom => atom.node_id === selectedAtomId)?.unit_id || null;
    renderRoadmap(); renderCourse();
    maybeStartOnboarding();
    return;
  }
  if (roadmapLoads.has(key)) return;
  roadmapLoads.add(key);
  roadmapCaption.textContent = window.t('Loading full course…');
  courseView.replaceChildren(loadingState('Loading your course atoms…'));
  courseView.hidden = false;
  try {
    const result = await roadmapRequest('roadmap');
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    rememberRoadmap(chat, result);
    chat.courseMode = result.mode;
    saveWorkspace();
    if (!selectedAtomId || !roadmap.atoms.some(atom => atom.node_id === selectedAtomId)) {
      selectedAtomId = roadmap.atoms.find(atom => atom.status !== 'complete' && !atom.locked)?.node_id
        || roadmap.atoms.find(atom => !atom.locked)?.node_id
        || roadmap.atoms[0]?.node_id || null;
    }
    const selectedAtom = roadmap.atoms.find(atom => atom.node_id === selectedAtomId);
    selectedUnitId = selectedAtom?.unit_id || null;
    renderRoadmap(); renderCourse();
    maybeStartOnboarding();
  } catch (error) {
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    errorNotification(error.message);
    if (cachedOutline(chat)) {
      renderRoadmapPreview();
      roadmapCaption.textContent = window.t(error.message);
      return;
    }
    roadmapCaption.textContent = window.t(error.message);
    roadmapList.replaceChildren();
    if (activeQuiz) return;
    courseView.textContent = window.t(error.message);
    courseView.hidden = false;
  } finally {
    roadmapLoads.delete(key);
  }
}

function renderRoadmap() {
  if (activeChat() && activeChat().selectedAtomId !== selectedAtomId) {
    activeChat().selectedAtomId = selectedAtomId;
    saveWorkspace();
  }
  roadmapList.replaceChildren();
  if (!roadmap) { roadmapCaption.textContent = window.t('Choose a processed document to see its atoms.'); return; }
  const done = roadmap.atoms.filter(atom => atom.status === 'complete').length;
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = roadmap.mode === 'linear' || onboardingState.status === 'complete';
  if (!chaptersMode) {
    roadmapCaption.textContent = window.t('Tell the agent about your goals to build a personalized roadmap.');
    return;
  }
  if (roadmap.chapters?.length) {
    const current = roadmap.chapters.find(chapter => chapter.unlocked && !chapter.quiz_complete);
    const skipped = Array.isArray(onboardingState.skipped) ? onboardingState.skipped : [];
    const skippedNote = skipped.length ? window.t(' · {count} skipped for your goals', { count: skipped.length }) : '';
    roadmapCaption.textContent = current
      ? `${window.t('Chapter {index} of {count} · {done}/{total} atoms complete', { index: current.index + 1, count: roadmap.chapters.length, done, total: roadmap.atoms.length })}${skippedNote}`
      : `${window.t('All chapters complete · {done}/{total} atoms', { done, total: roadmap.atoms.length })}${skippedNote}`;
    for (const chapter of roadmap.chapters) {
      const heading = document.createElement('div');
      heading.className = `roadmap-chapter${chapter.complete ? ' complete' : ''}${chapter.unlocked ? '' : ' locked'}`;
      const suffix = chapter.quiz_complete ? ' ✓'
        : chapter.complete ? window.t(' · chapter quiz due')
          : chapter.unlocked ? '' : window.t(' · locked');
      heading.textContent = `${window.t('Chapter {index} · {title}', { index: chapter.index + 1, title: chapter.title })}${suffix}`;
      roadmapList.append(heading);
      if (roadmap.adaptive?.enabled && Array.isArray(chapter.units)) {
        for (const unit of chapter.units) {
          const block = document.createElement('div'); block.className = 'roadmap-unit';
          const head = document.createElement('button'); head.type = 'button';
          head.className = `roadmap-unit-head${unit.status === 'complete' ? ' complete' : ''}`;
          head.textContent = window.t('Unit {order} · {title}', { order: unit.order, title: unit.title });
          head.disabled = courseBusy || !chapter.unlocked || unit.locked;
          head.addEventListener('click', () => {
            const first = unit.atom_ids.map(id => roadmap.atoms.find(item => item.node_id === id))
              .find(item => item && item.status !== 'complete')
              || roadmap.atoms.find(item => item.node_id === unit.atom_ids[0]);
            selectedUnitId = unit.unit_id; selectedAtomId = first?.node_id || null;
            atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
            renderRoadmap(); renderCourse();
            window.lmsShell?.afterAtomNavigate?.();
          });
          const meta = document.createElement('div'); meta.className = 'unit-meta';
          meta.textContent = `${depthLabel(unit.teaching_depth)} · ${window.t('{minutes} min', { minutes: unit.estimated_minutes })} · ${window.t(unit.atom_ids.length === 1 ? '{count} concept' : '{count} concepts', { count: unit.atom_ids.length })}${unit.status === 'complete' ? window.t(' · complete') : ''}`;
          if (chapter.plan?.stale) { const dot = document.createElement('span'); dot.className = 'lesson-warning'; dot.textContent = window.t(' · plan may be stale'); meta.append(dot); }
          block.append(head, meta);
          const rows = document.createElement('div'); rows.className = 'unit-atoms';
          for (const atomId of unit.atom_ids) {
            const atom = roadmap.atoms.find(item => item.node_id === atomId);
            if (!atom) continue;
            const row = courseButton(atom.title, () => {
              selectedAtomId = atom.node_id; selectedUnitId = unit.unit_id;
              atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
              renderRoadmap(); renderCourse();
              window.lmsShell?.afterAtomNavigate?.();
            });
            row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}${atom.locked ? ' locked' : ''}`;
            row.setAttribute('aria-label', `${atom.title}, ${window.t(atom.status.replace('_', ' '))}`);
            row.disabled = courseBusy || atom.locked;
            rows.append(row);
          }
          block.append(rows);
          roadmapList.append(block);
        }
        continue;
      }
      for (const atomId of chapter.atom_ids) {
        const atom = roadmap.atoms.find(item => item.node_id === atomId);
        if (!atom) continue;
        const row = courseButton(atom.title, () => {
          selectedAtomId = atom.node_id; atomResult = null; atomAnswers = []; chapterResult = null; chapterAnswers = [];
          renderRoadmap(); renderCourse();
          window.lmsShell?.afterAtomNavigate?.();
        });
        row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}${atom.locked ? ' locked' : ''}`;
        row.setAttribute('aria-label', `${atom.title}, ${window.t(atom.status.replace('_', ' '))}`);
        row.disabled = courseBusy || atom.locked;
        roadmapList.append(row);
      }
    }
    return;
  }
  roadmapCaption.textContent = window.t('{done}/{total} atoms complete', { done, total: roadmap.atoms.length });
  roadmap.atoms.forEach((atom, index) => {
    const row = courseButton(`${index + 1}. ${atom.title}`, () => {
      selectedAtomId = atom.node_id; atomResult = null; atomAnswers = []; renderRoadmap(); renderCourse();
      window.lmsShell?.afterAtomNavigate?.();
    });
    row.className = `roadmap-atom${atom.status === 'complete' ? ' complete' : ''}${atom.node_id === selectedAtomId ? ' selected' : ''}`;
    row.setAttribute('aria-label', `${atom.title}, ${window.t(atom.status.replace('_', ' '))}`);
    roadmapList.append(row);
  });
}

function appendCourseActionError(parent, actions) {
  const failure = courseActionError;
  if (!failure || failure.nodeId !== selectedAtomId || !actions.includes(failure.action)) return;
  const message = document.createElement('p');
  message.className = 'course-error course-action-error';
  message.setAttribute('role', 'alert');
  message.textContent = failure.message;
  parent.append(message);
}

function interactivePendingKey(chatId, documentId, unitId, sessionId) {
  return 'lms-interactive-pending:' + JSON.stringify([chatId, documentId, unitId, sessionId]);
}

function pendingInteractiveSubmission(unitId, sessionId) {
  const chat = activeChat();
  if (!chat || !sessionId) return null;
  const raw = localStorage.getItem(interactivePendingKey(chat.id, chat.documentId, unitId, sessionId));
  return raw ? JSON.parse(raw) : null;
}

async function prepareInteractiveSubmission(chatId, documentId, unitId, session, action, answer, retryPending) {
  const key = interactivePendingKey(chatId, documentId, unitId, session.session_id);
  const prepare = () => {
    const raw = localStorage.getItem(key);
    let pending = raw ? JSON.parse(raw) : null;
    if (pending) {
      if (!retryPending && (pending.action !== action || pending.answer !== answer)) {
        throw new Error('A previous submission is pending. Retry it or explicitly discard it before starting another.');
      }
      return pending;
    }
    if (retryPending) throw new Error('The pending submission is no longer available. Reload the lesson.');
    if (!session.question_id || !Number.isInteger(session.revision)) throw new Error('Reload the lesson before continuing.');
    pending = { action, answer, unit_id: unitId, session_id: session.session_id,
      question_id: session.question_id, revision: session.revision, language: session.language,
      submission_id: crypto.randomUUID() };
    localStorage.setItem(key, JSON.stringify(pending));
    return pending;
  };
  if (typeof navigator === 'undefined' || !navigator.locks) {
    throw new Error('Interactive submissions require browser Web Locks for safe retry across tabs.');
  }
  return navigator.locks.request(key, prepare);
}

function discardInteractiveSubmission(unitId, sessionId) {
  const chat = activeChat();
  if (chat && sessionId) localStorage.removeItem(interactivePendingKey(chat.id, chat.documentId, unitId, sessionId));
  renderCourse();
}

async function courseAction(action, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId, nodeId = selectedAtomId;
  const lessonUnitId = extra.unit_id || (action === 'teach' ? roadmap?.atoms?.find(atom => atom.node_id === nodeId)?.unit_id || nodeId : null);
  if (['teach', 'teach_unit', 'interactive_start'].includes(action) && lessonUnitId) {
    const chat = activeChat();
    chat.lessonContentPosition = { unitId: lessonUnitId, offset: chat.messages?.length || 0 };
    saveWorkspace();
  }
  courseActionError = null;
  courseBusy = true; activeCourseAction = action; renderCourse();
  try {
    const language = selectedTeachingLanguage();
    let payload = { node_id: nodeId, ...(language ? { language } : {}), ...extra };
    let pendingKey, pending, previousInteractive;
    if (['interactive_answer', 'interactive_clarify', 'interactive_continue'].includes(action)) {
      const session = (roadmap?.chapters || []).flatMap(chapter => chapter.units || [])
        .find(unit => unit.unit_id === extra.unit_id)?.interactive;
      if (!session?.session_id) throw new Error('Reload the lesson before continuing.');
      previousInteractive = session;
      pending = await prepareInteractiveSubmission(chatId, documentId, extra.unit_id, session, action, extra.answer || '', extra.retry_pending);
      pendingKey = interactivePendingKey(chatId, documentId, extra.unit_id, session.session_id);
      action = pending.action;
      payload = { node_id: nodeId, ...pending };
    }
    const result = await roadmapRequest(action, payload);
    if (pendingKey) {
      const current = JSON.parse(localStorage.getItem(pendingKey) || 'null');
      if (current?.submission_id === pending.submission_id) localStorage.removeItem(pendingKey);
    }
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    if (action === 'interactive_continue') {
      const next = (result.chapters || []).flatMap(chapter => chapter.units || [])
        .find(unit => unit.unit_id === extra.unit_id)?.interactive;
      if (next?.section && next.session_id === previousInteractive?.session_id && next.section_index !== previousInteractive.section_index) {
        const chat = activeChat();
        chat.lessonContentPosition = { unitId: extra.unit_id, offset: chat.messages?.length || 0 };
        saveWorkspace();
      }
    }
    rememberRoadmap(activeChat(), result); atomResult = result.result || null; atomAnswers = [];
    if (action === 'unit_submit') {
      unitAnswers = []; unitAnswerTestId = null;
    }
    if (['unit_submit', 'teach', 'teach_unit', 'interactive_start', 'interactive_continue', 'interactive_answer', 'interactive_clarify'].includes(action)) await loadAgentHistory(activeChat());
    renderRoadmap();
  } catch (error) { courseActionError = { action, nodeId, message: error.message }; errorNotification(error.message); }
  finally { courseBusy = false; activeCourseAction = null; renderCourse(); }
}

async function chapterAction(action, chapter, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId;
  courseBusy = true; renderCourse(); renderAgentMessages();
  try {
    const result = await roadmapRequest(action, { chapter, ...extra });
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    rememberRoadmap(activeChat(), result);
    if (action.startsWith('placement_')) {
      placementResult = result.result ? { ...result.result, chapter } : null;
      const activeChapter = result.chapters?.find(item => item.title === chapter);
      const nodeId = activeChapter?.node_placement?.blocked_id || activeChapter?.node_placement?.node_id;
      if (nodeId && result.atoms.some(atom => atom.node_id === nodeId)) {
        selectedAtomId = nodeId; selectedUnitId = null; activeChat().selectedAtomId = nodeId;
      }
      chapterResult = null;
    } else { chapterResult = result.result || null; placementResult = null; }
    chapterAnswers = [];
    if (action === 'chapter_submit') await loadAgentHistory(activeChat());
    renderRoadmap();
  } catch (error) { chapterResult = { error: error.message }; errorNotification(error.message); }
  finally { courseBusy = false; renderCourse(); renderAgentMessages(); }
}

async function onboardingAction(action, extra = {}) {
  const chatId = activeChat()?.id, documentId = activeChat()?.documentId;
  courseBusy = true; onboardingError = null; renderCourse();
  try {
    const result = await roadmapRequest(action, extra);
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId) return;
    const chat = activeChat();
    rememberRoadmap(chat, result);
    if (result.onboarding?.status === 'complete' && cachedOutline(chat)) {
      chat.outline.chapters = result.chapters.map(chapter => ({ title: chapter.title, atom_ids: chapter.atom_ids }));
      if (!result.atoms.some(atom => atom.node_id === selectedAtomId)) {
        selectedAtomId = result.atoms.find(atom => !atom.locked)?.node_id || result.atoms[0]?.node_id || null;
        chat.selectedAtomId = selectedAtomId;
      }
      saveWorkspace();
    }
    renderRoadmap();
    if (result.onboarding?.status === 'complete' && window.lmsShell?.getView?.() === 'graph') loadGraph(false);
  } catch (error) { onboardingError = error.message; errorNotification(error.message); }
  finally { courseBusy = false; renderCourse(); }
}

// Knowledge-graph courses start with the goal interview: as soon as the linear
// graph is ready, ask the first question without waiting for an opening-quiz
// choice. Existing conversations resume from their saved messages.
function maybeStartOnboarding() {
  const chat = activeChat();
  if (!chat?.documentId || !roadmap) return;
  if (roadmap.mode !== 'knowledge_graph') return;
  const onboardingState = roadmap.onboarding || {};
  if (onboardingState.status === 'complete') return;
  if (Array.isArray(onboardingState.messages) && onboardingState.messages.length) return;
  if (courseBusy || activeQuiz) return;
  void onboardingAction('onboarding_start');
}

function renderOnboarding() {
  const onboardingState = roadmap.onboarding || {};
  const card = document.createElement('div'); card.className = 'course-card onboarding-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = window.t('Onboarding · shape your course');
  const intro = document.createElement('p');
  intro.textContent = window.t('Answer up to four questions to shape your roadmap, or finish whenever you are ready.');
  card.append(heading, intro);
  const log = document.createElement('div'); log.className = 'onboarding-messages';
  const messages = onboardingState.messages || [];
  if (!messages.length) {
    const empty = document.createElement('p');
    empty.textContent = courseBusy ? window.t('Preparing the first question…') : window.t('Starting onboarding…');
    log.append(empty);
  }
  for (const message of messages) {
    const bubble = document.createElement('div');
    bubble.className = `agent-message ${message.role}`;
    if (message.role === 'assistant') appendMarkdown(bubble, message.content);
    else { bubble.textContent = message.content; setTextDirection(bubble, message.content); }
    log.append(bubble);
  }
  card.append(log);
  if (onboardingError) {
    const error = document.createElement('p'); error.className = 'course-error';
    error.textContent = window.t(onboardingError); card.append(error);
    if (onboardingState.status === 'not_started') {
      card.append(courseButton('Retry onboarding', () => onboardingAction('onboarding_start'), true));
    }
  }
  if (onboardingState.status !== 'complete') {
    const form = document.createElement('div'); form.className = 'onboarding-form';
    const input = document.createElement('textarea');
    input.rows = 2; input.maxLength = 2000; input.dir = 'auto'; input.placeholder = window.t('Type your answer…'); input.disabled = courseBusy;
    const send = courseButton('Send answer', () => {
      const text = input.value.trim();
      if (text) onboardingAction('onboarding_reply', { message: text });
    }, true);
    send.disabled = courseBusy;
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); send.click(); }
    });
    form.append(input, send); card.append(form);
    if (onboardingState.status === 'in_progress') {
      const finish = courseButton('Finish and build my roadmap', () => onboardingAction('onboarding_build'));
      finish.disabled = courseBusy; card.append(finish);
    }
  }
  courseView.append(card);
}

