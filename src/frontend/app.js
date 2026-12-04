const input = document.getElementById('file-input');
const fileList = document.getElementById('file-list');
const count = document.getElementById('file-count');
const uploadBox = document.getElementById('upload-box');
const chatList = document.getElementById('chat-list');
const processButton = document.getElementById('process-button');
const courseName = document.getElementById('course-name');
const outputMode = document.getElementById('output-mode');
const notice = document.getElementById('demo-note');
const dbStatus = document.getElementById('db-status');
const progressBox = document.getElementById('processing-progress');
const progressBar = document.getElementById('progress-bar');
const progressStage = document.getElementById('progress-stage');
const progressPercent = document.getElementById('progress-percent');
const progressElapsed = document.getElementById('progress-elapsed');
const progressMessage = document.getElementById('progress-message');
const progressLog = document.getElementById('progress-log');
let uploads = [];
let selected = null;
let dbReady = false;
let lastHistoryKey = '';

function modeLabel() {
  return outputMode.value === 'linear' ? 'reading path' : 'knowledge graph';
}

function updateProcessButton() {
  processButton.textContent = outputMode.value === 'linear' ? 'Build reading path' : 'Build knowledge graph';
}
outputMode.addEventListener('change', updateProcessButton);
updateProcessButton();

function renderHistory(history, currentMessage) {
  // Calls without a server history (e.g. the final CSV response) keep the log.
  if (!Array.isArray(history)) return;
  const entries = history.slice();
  // The newest entry is already shown as the live message above the log.
  if (entries.length && entries[entries.length - 1].message === currentMessage) entries.pop();
  const recent = entries.slice(-6);
  const key = recent.map(entry => `${entry.stage}|${entry.message}`).join('\n');
  if (key === lastHistoryKey) return;
  lastHistoryKey = key;
  progressLog.replaceChildren(...recent.map(entry => {
    const row = document.createElement('li');
    if (entry.stage) {
      const stage = document.createElement('span');
      stage.className = 'log-stage';
      stage.textContent = entry.stage;
      row.append(stage);
    }
    const text = document.createElement('span');
    text.textContent = entry.message;
    row.append(text);
    return row;
  }));
  progressLog.scrollTop = progressLog.scrollHeight;
}

function resetProgressLog() {
  lastHistoryKey = '';
  progressLog.replaceChildren();
}

function showProgress({ stage, percent, message, elapsedSeconds, history }) {
  progressBox.hidden = false;
  progressStage.textContent = stage || 'Processing';
  progressBar.value = Math.max(0, Math.min(100, Number(percent) || 0));
  progressPercent.textContent = `${Math.round(progressBar.value)}%`;
  const elapsed = Math.max(0, Number(elapsedSeconds) || 0);
  progressElapsed.textContent = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`;
  progressMessage.textContent = message || '';
  renderHistory(history, message);
}

async function watchProgress(jobId, isActive) {
  while (isActive()) {
    try {
      const response = await fetch(`/api/progress?id=${encodeURIComponent(jobId)}`, { cache: 'no-store' });
      if (response.ok) {
        const state = await response.json();
        showProgress(state);
        if (state.resumed) notice.textContent = 'This file matches a previous upload. Resuming from its saved progress.';
        if (state.status === 'complete' || state.status === 'failed') return;
      }
    } catch { /* the upload request will report a server disconnect */ }
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
}

// The backend stores uploaded PDF chunks in PostgreSQL and saves the generated
// knowledge graph in Neo4j; show both storage states up front
// so a missing DATABASE_URL or NEO4J_URI is caught before an upload.
async function refreshDbStatus() {
  dbReady = false;
  dbStatus.className = 'db-status checking';
  dbStatus.innerHTML = '<i></i> Checking storage…';
  try {
    const response = await fetch('/api/database-status');
    const body = await response.json().catch(() => ({}));
    if (response.ok && body.ok) {
      dbReady = true;
      dbStatus.className = 'db-status ok';
      dbStatus.innerHTML = '<i></i> PostgreSQL + Neo4j connected';
    } else {
      dbStatus.className = 'db-status bad';
      dbStatus.innerHTML = `<i></i> Storage not ready: ${body.error || 'unknown error'}`;
    }
  } catch {
    dbStatus.className = 'db-status bad';
    dbStatus.innerHTML = '<i></i> Storage not ready: the server did not answer the status check.';
  }
}
refreshDbStatus();

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function addFiles(files) {
  for (const file of files) {
    if (!file.name.toLowerCase().endsWith('.pdf') || file.size > 20 * 1024 * 1024) {
      notice.textContent = 'Choose a PDF file smaller than 20 MB.';
      continue;
    }
    const item = { file, result: null, state: 'Ready to process' };
    uploads.unshift(item);
    selected = item;
    const chat = document.createElement('button');
    chat.className = 'chat-item';
    chat.type = 'button';
    chat.textContent = file.name;
    chat.title = file.name;
    chat.addEventListener('click', () => {
      selected = item;
      courseName.value ||= file.name.replace(/\.pdf$/i, '');
      document.querySelectorAll('.chat-item').forEach(entry => entry.classList.toggle('active', entry === chat));
      renderFiles();
    });
    chatList.prepend(chat);
  }
  if (selected) courseName.value = selected.file.name.replace(/\.pdf$/i, '');
  processButton.disabled = !selected;
  notice.textContent = selected ? `PDF selected. Build its ${modeLabel()} when ready.` : notice.textContent;
  renderFiles();
}

function renderFiles() {
  count.textContent = `${uploads.length} ${uploads.length === 1 ? 'file' : 'files'}`;
  fileList.replaceChildren();
  if (!uploads.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.textContent = 'Files you upload will appear here.';
    fileList.append(empty);
    return;
  }
  for (const item of uploads) {
    const row = document.createElement('div');
    row.className = 'file-row';
    const icon = document.createElement('span');
    icon.className = 'file-icon';
    icon.textContent = item.result ? 'CSV' : 'PDF';
    const info = document.createElement('div');
    info.className = 'file-info';
    const name = document.createElement('div');
    name.className = 'file-name';
    name.textContent = item.result?.name || item.file.name;
    const meta = document.createElement('div');
    meta.className = 'file-meta';
    meta.textContent = `${formatSize(item.result?.size ?? item.file.size)} · ${item.result ? (item.result.mode === 'linear' ? 'Reading path CSV' : 'Graph stored in Neo4j + CSV') : 'Source PDF'}`;
    info.append(name, meta);
    const state = document.createElement('span');
    state.className = 'file-state';
    state.textContent = item.state;
    row.append(icon, info, state);
    if (item.result) {
      const link = document.createElement('a');
      link.className = 'download';
      link.href = item.result.url;
      link.download = item.result.name;
      link.textContent = 'Download';
      row.append(link);
    }
    fileList.append(row);
  }
}

input.addEventListener('change', event => {
  addFiles(Array.from(event.target.files || []));
  input.value = '';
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
  if (!selected || processButton.disabled) return;
  const item = selected;
  const name = courseName.value.trim();
  const mode = outputMode.value;
  if (!name) {
    notice.textContent = 'Enter a course name before processing.';
    courseName.focus();
    return;
  }
  if (!dbReady) {
    notice.textContent = `The storage is not ready yet — fix the status message above before building the ${mode === 'linear' ? 'reading path' : 'graph'}.`;
    return;
  }
  processButton.disabled = true;
  processButton.textContent = 'Building…';
  item.state = 'Processing';
  resetProgressLog();
  const jobId = window.crypto?.randomUUID
    ? window.crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  showProgress({ stage: 'Uploading PDF', percent: 0, message: 'Sending the PDF to the server.' });
  notice.textContent = 'Processing has started. Progress and the current stage are shown below.';
  renderFiles();
  let keepWatching = true;
  const progressWatcher = watchProgress(jobId, () => keepWatching);
  try {
    const params = new URLSearchParams({ kind: document.getElementById('document-kind').value, name, mode });
    const { blob, disposition } = await new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('POST', `/api/process?${params}`);
      request.responseType = 'blob';
      request.setRequestHeader('Content-Type', 'application/pdf');
      request.setRequestHeader('X-File-Name', encodeURIComponent(item.file.name));
      request.setRequestHeader('X-File-Last-Modified', String(item.file.lastModified || ''));
      request.setRequestHeader('X-File-Type', item.file.type || 'application/pdf');
      request.setRequestHeader('X-Job-Id', jobId);
      request.upload.addEventListener('progress', event => {
        if (event.lengthComputable) showProgress({ stage: 'Uploading PDF', percent: 5 * event.loaded / event.total, message: `Uploading PDF: ${formatSize(event.loaded)} of ${formatSize(event.total)}.` });
      });
      request.addEventListener('load', async () => {
        if (request.status >= 200 && request.status < 300) {
          resolve({ blob: request.response, disposition: request.getResponseHeader('Content-Disposition') || '' });
          return;
        }
        let body = {};
        try { body = JSON.parse(await request.response.text()); } catch { /* use status fallback */ }
        reject(new Error([body.stage, body.error].filter(Boolean).join(': ') || `Processing failed (${request.status}).`));
      });
      request.addEventListener('error', () => reject(new Error('The server connection was lost while processing the PDF.')));
      request.addEventListener('abort', () => reject(new Error('PDF processing was cancelled.')));
      request.send(item.file);
    });
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const resultSuffix = mode === 'linear' ? '-reading-path.csv' : '-graph.csv';
    item.result = { url: URL.createObjectURL(blob), name: match?.[1] || `${name.replace(/[^a-z0-9_-]+/gi, '-')}${resultSuffix}`, size: blob.size, mode };
    item.state = 'Ready to download';
    const doneMessage = mode === 'linear'
      ? 'Linear reading path CSV is ready.'
      : 'Graph saved to Neo4j and CSV is ready.';
    showProgress({ stage: 'Complete', percent: 100, message: doneMessage });
    notice.textContent = mode === 'linear'
      ? 'Reading path ready. Download the CSV from the file list.'
      : 'Graph stored in Neo4j. Download the CSV from the file list.';
  } catch (error) {
    item.state = 'Failed';
    progressStage.textContent = 'Failed';
    progressMessage.textContent = error.message;
    notice.textContent = error.message;
  } finally {
    keepWatching = false;
    await progressWatcher;
    updateProcessButton();
    processButton.disabled = !selected;
    renderFiles();
  }
});
document.getElementById('new-chat').addEventListener('click', () => {
  selected = null;
  courseName.value = '';
  document.querySelectorAll('.chat-item').forEach(item => item.classList.remove('active'));
  processButton.disabled = true;
});
