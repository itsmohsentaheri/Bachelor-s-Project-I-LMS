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
  closeAtomFullList();
  const navigatorDialog = document.getElementById('course-atoms-dialog');
  if (navigatorDialog?.open) navigatorDialog.close();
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
  const emptyNavigator = document.getElementById('course-atoms-empty');
  if (emptyNavigator) emptyNavigator.hidden = visible;
  atomFullList.hidden = !visible;
  if (!visible || !showAtomList) closeAtomFullList();
  if (!visible) return;

  const fullListButton = document.getElementById('full-atom-list');
  fullListButton.textContent = window.t('Full list');
  fullListButton.hidden = false;
  atomStrip.replaceChildren();
  atomStrip.classList.toggle('with-onboarding', onboardingNode);
  if (showAtomList) renderAtomFullList(atoms);
  atomStrip.hidden = false;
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
  const title = document.createElement('h2'); title.id = 'atom-full-list-title'; title.textContent = window.t('All course atoms');
  const back = document.createElement('button'); back.type = 'button'; back.textContent = window.t('Back to current atom');
  back.addEventListener('click', closeAtomFullList);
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
    open.addEventListener('click', () => selectAtom(atom.node_id));
    const actions = document.createElement('div'); actions.className = 'atom-list-actions';
    actions.append(detailsButton, open);
    card.append(name, objective, actions, details); list.append(card);
  });
  atomFullList.append(list);
}

function closeAtomFullList() {
  showAtomList = false;
  const dialog = document.getElementById('atom-full-list-dialog');
  if (dialog?.open) dialog.close();
}

document.getElementById('atom-full-list-dialog').addEventListener('close', () => { showAtomList = false; });
document.getElementById('full-atom-list').addEventListener('click', () => {
  const navigatorDialog = document.getElementById('course-atoms-dialog');
  if (navigatorDialog?.open) navigatorDialog.close();
  const dialog = document.getElementById('atom-full-list-dialog');
  showAtomList = true;
  atomFullList.hidden = false;
  renderAtomFullList(roadmap?.atoms || []);
  if (!dialog.open) dialog.showModal();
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
