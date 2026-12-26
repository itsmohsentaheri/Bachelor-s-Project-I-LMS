function renderQuiz() {
  if (activeChat()) {
    activeChat().quiz = activeQuiz?.loading ? null : activeQuiz;
    saveWorkspace();
  }
  if (!activeQuiz) return;
  courseView.hidden = false;
  courseView.replaceChildren();
  const card = document.createElement('section');
  card.className = 'quiz-card';
  const heading = document.createElement('div');
  heading.className = 'quiz-progress';
  heading.textContent = activeQuiz.error ? window.t('Quiz unavailable') : activeQuiz.review
    ? window.t('Results · {score}%', { score: activeQuiz.result.score })
    : window.t('Question {index} of {count}', { index: activeQuiz.index + 1, count: activeQuiz.questions.length });
  card.append(heading);
  if (activeQuiz.loading) {
    const p = document.createElement('p'); p.textContent = window.t('Preparing questions from the full document…'); card.append(p);
  } else if (activeQuiz.error) {
    const p = document.createElement('p'); p.textContent = window.t(activeQuiz.error); card.append(p);
  } else if (activeQuiz.review) {
    const score = document.createElement('h3'); score.textContent = window.t('You scored {score}%', { score: activeQuiz.result.score }); card.append(score);
    activeQuiz.questions.forEach((q, i) => {
      const block = document.createElement('article'); block.className = 'quiz-review';
      const prompt = document.createElement('strong'); appendMarkdownInline(prompt, `${i + 1}. ${q.question}`);
      const details = document.createElement('div'); details.className = 'quiz-review-details';
      const answer = activeQuiz.result.review[i];
      const detailText = answer.type === 'explanatory'
        ? `${window.t('Your answer: {selected} · Expected idea: {answer}', { selected: answer.selected, answer: answer.answer })}${answer.explanation ? ` — ${answer.explanation}` : ''}`
        : `${window.t('Your answer: {selected} · Correct answer: {answer}', { selected: answer.selected, answer: answer.answer })}${answer.explanation ? ` — ${answer.explanation}` : ''}`;
      appendMarkdown(details, detailText);
      block.append(prompt, details); card.append(block);
    });
    const reportName = activeQuiz.final ? 'final-quiz.md' : 'quiz.md';
    const link = document.createElement('a'); link.className = 'quiz-report-link'; link.href = activeQuiz.result.report_url; link.download = reportName; link.textContent = window.t('Download {name}', { name: reportName }); card.append(link);
    card.append(courseButton(activeQuiz.final ? 'Return to the course' : 'Continue to the atoms', () => {
      const wasFinal = activeQuiz.final;
      activeQuiz = null;
      if (activeChat()) activeChat().quiz = null;
      showAtomList = false;
      if (!wasFinal) {
        courseNotification(window.t('Opening quiz complete. Preparing your onboarding questions.'));
        if (roadmap?.mode === 'knowledge_graph') void onboardingAction('onboarding_start');
      }
      saveChatView();
      if (wasFinal || roadmap?.mode !== 'knowledge_graph') loadRoadmap();
    }, true));
  } else {
    const q = activeQuiz.questions[activeQuiz.index];
    const title = document.createElement('h3'); appendMarkdownInline(title, q.question); card.append(title);
    if (q.type === 'explanatory') {
      const response = document.createElement('textarea'); response.rows = 5; response.maxLength = 5000;
      response.className = 'quiz-response'; response.dir = 'auto'; response.placeholder = window.t('Explain your answer…');
      response.setAttribute('aria-label', window.t('Your answer')); response.value = activeQuiz.answers[activeQuiz.index] || '';
      response.addEventListener('input', () => {
        activeQuiz.answers[activeQuiz.index] = response.value;
        const submit = card.querySelector('.quiz-controls button.primary');
        if (submit) submit.disabled = !response.value.trim();
      });
      card.append(response);
    } else {
      const options = document.createElement('div'); options.className = 'quiz-options';
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option'; setTextDirection(label, q.options[letter]);
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = 'quiz-answer'; radio.value = letter; radio.checked = activeQuiz.answers[activeQuiz.index] === letter;
        radio.addEventListener('change', () => { activeQuiz.answers[activeQuiz.index] = letter; renderQuiz(); });
        const marker = document.createElement('bdi'); marker.className = 'quiz-option-marker'; marker.dir = 'ltr'; marker.textContent = `${letter}.`;
        const text = document.createElement('span'); appendMarkdownInline(text, q.options[letter]);
        label.append(radio, marker, text); options.append(label);
      }
      card.append(options);
    }
    const controls = document.createElement('div'); controls.className = 'quiz-controls';
    if (activeQuiz.index > 0) { const back = document.createElement('button'); back.type = 'button'; back.textContent = window.t('Previous'); back.addEventListener('click', () => { activeQuiz.index--; renderQuiz(); }); controls.append(back); }
    const next = document.createElement('button'); next.type = 'button'; next.className = 'primary'; next.textContent = window.t(activeQuiz.index === activeQuiz.questions.length - 1 ? 'Finish quiz' : 'Next');
    next.disabled = !String(activeQuiz.answers[activeQuiz.index] || '').trim();
    next.addEventListener('click', async () => {
      if (activeQuiz.index < activeQuiz.questions.length - 1) { activeQuiz.index++; renderQuiz(); return; }
      next.disabled = true; next.textContent = window.t('Reviewing…');
      const quizState = activeQuiz, chat = activeChat();
      try {
        quizState.result = await quizRequest(quizState.final ? 'final_quiz_submit' : 'quiz_submit', { quiz_id: quizState.quizId, answers: quizState.answers });
        quizState.review = true;
        if (!quizState.final) {
          chat.initialKnowledgeChoice = 'complete';
          roadmapCache.delete(roadmapKey(chat));
          void preloadRoadmap(chat, true);
        }
        if (quizState.final) chat.finalQuizReport = quizState.result.report_url; else chat.quizReport = quizState.result.report_url;
        const savedDoc = savedDocs.find(doc => doc.id === chat?.documentId);
        if (savedDoc && !quizState.final) savedDoc.quizReport = quizState.result.report_url;
        saveWorkspace();
        const upload = uploads.find(item => item.chatId === chat.id);
        if (upload && !quizState.final) upload.quizReport = quizState.result.report_url;
        saveWorkspace();
        if (activeChatId === chat.id) renderFiles();
      } catch (error) { quizState.error = error.message; errorNotification(error.message); }
      if (activeChatId === chat.id) renderQuiz();
    }); controls.append(next); card.append(controls);
  }
  courseView.append(card);
}

async function startQuiz(final = false) {
  const chat = activeChat();
  activeQuiz = { loading: true, final, index: 0, answers: [], questions: [] };
  renderLearningStart();
  renderQuiz();
  try {
    const quiz = await quizRequest(final ? 'final_quiz_generate' : 'quiz_generate');
    chat.quiz = { quizId: quiz.quiz_id, final, questions: quiz.questions, answers: [], index: 0, review: false };
    if (!final) courseNotification(window.t('Opening quiz is ready. Finish it to start the course.'));
  } catch (error) {
    chat.quiz = { error: error.message, final, questions: [], answers: [] };
    errorNotification(error.message);
    if (!final) chat.initialKnowledgeChoice = null;
  }
  if (activeChatId === chat.id) { activeQuiz = chat.quiz; renderLearningStart(); renderQuiz(); }
  else saveWorkspace();
}

input.addEventListener('change', event => {
  addFiles(Array.from(event.target.files || []));
  input.value = '';
});
graphImportButton.addEventListener('click', () => graphFileInput.click());
graphFileInput.addEventListener('change', async () => {
  const file = graphFileInput.files?.[0];
  graphFileInput.value = '';
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) { notice.textContent = window.t('Graph files must be smaller than 20 MB.'); errorNotification(notice.textContent); return; }
  graphImportButton.disabled = true;
  graphImportButton.textContent = window.t('Importing graph…');
  notice.textContent = window.t('Validating the graph and publishing it to Neo4j…');
  try {
    const response = await fetch('/api/graph-upload', { method: 'POST', headers: {
      'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name)
    }, body: file });
    const responseText = await response.text();
    let body;
    try { body = JSON.parse(responseText); }
    catch { throw new Error(/method not allowed|not found/i.test(responseText)
      ? window.t('The running server does not have the graph import route yet. Restart the LMS backend, then try again.')
      : window.t('The server returned an unexpected response ({status}).', { status: response.status })); }
    if (!response.ok) throw new Error(body.error || window.t('The graph import failed.'));
    const chat = createChat(file.name, body.document_id);
    chat.documentId = body.document_id;
    chat.courseMode = 'knowledge_graph';
    chat.initialKnowledgeChoice = null;
    chat.courseName = file.name.replace(/\.[^.]+$/, '');
    const csvBlob = new Blob([body.csv], { type: 'text/csv;charset=utf-8' });
    const item = { file, sourceUrl: body.source_url, result: { url: body.download_url, name: `${file.name.replace(/\.[^.]+$/, '')}-graph.csv`, size: csvBlob.size, mode: 'knowledge_graph', documentId: body.document_id }, state: 'Graph imported', chatId: chat.id };
    item.id = chat.id;
    uploads.unshift(item); selected = item;
    storeFile(`${item.id}:source`, file).catch(error => { notice.textContent = window.t('Could not save {name}: {message}', { name: file.name, message: error.message }); errorNotification(notice.textContent); });
    courseName.value = file.name.replace(/\.[^.]+$/, '');
    saveChatView();
    const saved = savedDocs.find(doc => doc.id === body.document_id);
    if (saved) { saved.name = file.name; saved.graphDownloadUrl = body.download_url; saved.sourceUrl = body.source_url; saved.mode = 'knowledge_graph'; }
    else savedDocs.unshift({ id: body.document_id, name: file.name, graphDownloadUrl: body.download_url, sourceUrl: body.source_url, mode: 'knowledge_graph' });
    processButton.disabled = true;
    showAtomList = false;
    saveWorkspace(); renderChats(); renderDocumentOptions(); renderAgentMessages(); renderCourse(); renderFiles();
    renderGraphPreview(); renderRoadmapPreview(); void setupCourseWindow(chat);
    window.lmsShell?.onCourseCreated?.(chat);
    const cycleNote = body.removed_cycle_edges
      ? window.t(body.removed_cycle_edges === 1 ? ' Removed {count} cycle-forming link.' : ' Removed {count} cycle-forming links.', { count: body.removed_cycle_edges })
      : '';
    notice.textContent = `${window.t('Imported {nodes} nodes and {edges} edges.', { nodes: body.nodes, edges: body.edges })}${cycleNote}${window.t(' The graph is ready in the agent, quiz, and graph view.')}`;
  } catch (error) { notice.textContent = window.t(error.message); errorNotification(error.message); }
  finally { graphImportButton.disabled = false; graphImportButton.textContent = window.t('Import an existing graph'); }
});
for (const eventName of ['dragenter', 'dragover']) uploadBox.addEventListener(eventName, event => {
  event.preventDefault();
  uploadBox.classList.add('dragging');
});
for (const eventName of ['dragleave', 'drop']) uploadBox.addEventListener(eventName, event => {
  event.preventDefault();
  uploadBox.classList.remove('dragging');
});
uploadBox.addEventListener('drop', event => addFiles(Array.from(event.dataTransfer.files || [])));
processButton.addEventListener('click', async () => {
  if (!selected || selected.sourceUnavailable || processButton.disabled) return;
  const item = selected;
  const processingChatId = activeChatId;
  const name = courseName.value.trim();
  const mode = outputMode.value;
  const kind = documentKind.value;
  if (!name) {
    notice.textContent = window.t('Enter a course name before processing.');
    errorNotification(notice.textContent);
    courseName.focus();
    return;
  }
  if (!window.storageReady) {
    notice.textContent = window.t('The storage is not ready yet — fix the status message above before building the {mode}.', { mode: window.t(mode === 'linear' ? 'reading path' : 'graph') });
    errorNotification(notice.textContent);
    return;
  }
  if (item.missingFile) {
    processButton.disabled = true;
    processButton.textContent = window.t('Preparing file…');
    try {
      let file = item.id && await restoreFile(`${item.id}:source`);
      if (!file && item.sourceUrl) {
        const response = await fetch(item.sourceUrl);
        if (response.ok) file = new File([await response.blob()], item.file.name, { type: item.file.type || 'application/pdf', lastModified: item.file.lastModified || Date.now() });
      }
      if (!file) throw new Error(window.t('The saved PDF is missing. Upload it again to process it.'));
      item.file = file;
      item.missingFile = false;
    } catch (error) {
      item.sourceUnavailable = true;
      errorNotification(error.message);
      if (activeChatId === processingChatId) { notice.textContent = window.t(error.message); updateProcessButton(); }
      renderFiles();
      return;
    }
  }
  processButton.disabled = true;
  if (activeChatId === processingChatId) processButton.textContent = window.t('Building…');
  item.state = 'Processing';
  const processingChat = chats.find(chat => chat.id === processingChatId);
  processingChat.progress = { stage: 'Uploading PDF', percent: 0, message: 'Sending the PDF to the server.' };
  saveWorkspace();
  resetProgressLog();
  const jobId = window.crypto?.randomUUID
    ? window.crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  item.jobId = jobId;
  showProgress({ stage: 'Uploading PDF', percent: 0, message: 'Sending the PDF to the server.' });
  notice.textContent = window.t('Processing has started. Progress and the current stage are shown below.');
  renderFiles();
  let keepWatching = true;
  const progressWatcher = watchProgress(jobId, () => keepWatching, processingChatId);
  try {
    const params = new URLSearchParams({ kind, name, mode });
    if (item.uploadPromise) await item.uploadPromise;
    const { blob, disposition, documentId, resultUrl, graphLogUrl } = await new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('POST', `/api/process?${params}`);
      request.responseType = 'blob';
      request.setRequestHeader('Content-Type', 'application/pdf');
      request.setRequestHeader('X-File-Name', encodeURIComponent(item.file.name));
      request.setRequestHeader('X-File-Last-Modified', String(item.file.lastModified || ''));
      request.setRequestHeader('X-File-Type', item.file.type || 'application/pdf');
      request.setRequestHeader('X-Job-Id', jobId);
      request.setRequestHeader('X-Chat-Id', processingChatId);
      request.upload.addEventListener('progress', event => {
        if (!event.lengthComputable || processingChat.progress?.stage !== 'Uploading PDF') return;
        processingChat.progress = {
          stage: 'Uploading PDF', percent: 5 * event.loaded / event.total,
          message: 'Uploading PDF: {loaded} of {total}.',
          messageVars: { loaded: formatSize(event.loaded), total: formatSize(event.total) }
        };
        if (activeChatId === processingChatId) showProgress(processingChat.progress);
      });
      request.addEventListener('load', async () => {
        if (request.status >= 200 && request.status < 300) {
          resolve({ blob: request.response, disposition: request.getResponseHeader('Content-Disposition') || '', documentId: request.getResponseHeader('X-Document-Id') || '', resultUrl: request.getResponseHeader('X-Result-Url') || '', graphLogUrl: request.getResponseHeader('X-Graph-Log-Url') || '' });
          return;
        }
        let body = {};
        try { body = JSON.parse(await request.response.text()); } catch { /* use status fallback */ }
        const error = new Error(body.error || window.t('Processing failed ({status}).', { status: request.status }));
        error.paused = body.paused;
        reject(error);
      });
      request.addEventListener('error', () => reject(new Error(window.t('The server connection was lost while processing the PDF.'))));
      request.addEventListener('abort', () => reject(new Error(window.t('PDF processing was cancelled.'))));
      request.send(item.file);
    });
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const resultSuffix = mode === 'linear' ? '-reading-path.csv' : '-graph.csv';
    item.result = { url: resultUrl || URL.createObjectURL(blob), name: match?.[1] || `${name.replace(/[^a-z0-9_-]+/gi, '-')}${resultSuffix}`, size: blob.size, mode, documentId };
    item.graphLogUrl = graphLogUrl;
    if (resultUrl) item.sourceUrl = item.sourceUrl || `/api/file?id=${encodeURIComponent(item.id)}&kind=source`;
    storeFile(`${item.id}:result`, blob).catch(error => { notice.textContent = window.t('Could not save the CSV: {message}', { message: error.message }); errorNotification(notice.textContent); });
    item.state = 'Ready to download';
    const chat = chats.find(entry => entry.id === item.chatId);
    if (chat && documentId) {
      chat.documentId = documentId;
      chat.courseMode = mode;
      chat.initialKnowledgeChoice = null;
      chat.outline = null;
      const existing = savedDocs.find(doc => doc.id === documentId);
      if (existing) { existing.name = item.file.name; existing.sourceUrl = item.sourceUrl; existing.mode = mode; existing.graphLogUrl = graphLogUrl; }
      else savedDocs.unshift({ id: documentId, name: item.file.name, sourceUrl: item.sourceUrl, mode, graphLogUrl });
      saveWorkspace();
      renderDocumentOptions();
      if (activeChatId === processingChatId) {
        renderAgentMessages(); renderCourse(); renderGraphPreview(); renderRoadmapPreview();
      }
    }
    saveWorkspace();
    const doneMessage = mode === 'linear'
      ? 'Linear course ready. Start teaching from the roadmap.'
      : 'Graph saved to Neo4j and CSV is ready.';
    processingChat.progress = { ...processingChat.progress, stage: 'Complete', percent: 100, message: doneMessage, messageVars: undefined };
    saveWorkspace();
    if (activeChatId === processingChatId) {
      showProgress(processingChat.progress);
      notice.textContent = mode === 'linear'
        ? window.t('Linear course ready. Download the reading path CSV from the file list, then follow the roadmap.')
        : window.t('Graph stored in Neo4j. Download the CSV from the file list.');
    }
    renderFiles();
    void setupCourseWindow(processingChat);
    window.lmsShell?.onCourseCreated?.(processingChat);
  } catch (error) {
    item.state = error.paused ? 'Paused' : 'Failed';
    if (!error.paused) errorNotification(error.message);
    processingChat.progress = { ...processingChat.progress, stage: error.paused ? 'Paused' : 'Failed', percent: processingChat.progress?.percent || 0, message: error.message, messageVars: undefined };
    saveWorkspace();
    if (activeChatId === processingChatId) {
      progressStage.textContent = window.t(error.paused ? 'Paused' : 'Failed');
      progressMessage.textContent = window.t(error.message);
      notice.textContent = window.t(error.message);
    }
  } finally {
    delete item.jobId;
    keepWatching = false;
    await progressWatcher;
    if (activeChatId === processingChatId) updateProcessButton();
    processButton.disabled = !selected || selected.sourceUnavailable || selected.state === 'Processing' || !selected.file.name.toLowerCase().endsWith('.pdf');
    renderFiles();
  }
});
