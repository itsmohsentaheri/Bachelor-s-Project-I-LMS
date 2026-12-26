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
