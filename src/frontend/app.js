const input = document.getElementById('file-input');
const fileList = document.getElementById('file-list');
const count = document.getElementById('file-count');
const uploadBox = document.getElementById('upload-box');
const chatList = document.getElementById('chat-list');
const processButton = document.getElementById('process-button');
const courseName = document.getElementById('course-name');
const notice = document.getElementById('demo-note');
const dbStatus = document.getElementById('db-status');
let uploads = [];
let selected = null;
let dbReady = false;

// The server builds the graph from the chunks in the user's pgvector database
// and stores the generated knowledge graph in Neo4j; show both states up front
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
      dbStatus.innerHTML = '<i></i> Storage ready — book chunks + Neo4j graph store found';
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
  notice.textContent = selected ? 'PDF selected. Build its learning graph when ready.' : notice.textContent;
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
    meta.textContent = `${formatSize(item.result?.size ?? item.file.size)} · ${item.result ? 'Graph stored in Neo4j + CSV' : 'Source PDF'}`;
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
  if (!name) {
    notice.textContent = 'Enter a course name before processing.';
    courseName.focus();
    return;
  }
  if (!dbReady) {
    notice.textContent = 'The storage is not ready yet — fix the status message above before building the graph.';
    return;
  }
  processButton.disabled = true;
  processButton.textContent = 'Building graph…';
  item.state = 'Processing';
  notice.textContent = 'The graph is being built from your book chunks and stored in Neo4j. This may take several minutes.';
  renderFiles();
  try {
    const params = new URLSearchParams({ kind: document.getElementById('document-kind').value, name });
    const response = await fetch(`/api/process?${params}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/pdf', 'X-File-Name': encodeURIComponent(item.file.name) },
      body: item.file
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.error || `Processing failed (${response.status}).`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename="?([^";]+)"?/i);
    item.result = { url: URL.createObjectURL(blob), name: match?.[1] || `${name.replace(/[^a-z0-9_-]+/gi, '-')}-graph.csv`, size: blob.size };
    item.state = 'Ready to download';
    notice.textContent = 'Graph stored in Neo4j. Download the CSV from the file list.';
  } catch (error) {
    item.state = 'Failed';
    notice.textContent = error.message;
  } finally {
    processButton.textContent = 'Build learning graph';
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
