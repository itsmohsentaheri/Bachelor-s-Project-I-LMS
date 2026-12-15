const http = require('node:http');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { spawn } = require('node:child_process');

const root = __dirname;
const projectRoot = path.resolve(root, '..', '..', '..');
function isProjectDirectory(directory) {
  return fsSync.existsSync(path.join(directory, 'src', 'agent', 'gen_graph', 'knowledge_graph'));
}

const projectCandidates = [
  process.env.BACHELOR_PROJECT_DIR,
  projectRoot,
  path.join(root, 'script', 'Bachelor-s-Project-I-LMS')
].filter(Boolean).map(directory => path.resolve(directory));
const project = projectCandidates.find(isProjectDirectory) || projectCandidates[0];
const processor = path.join(root, 'process_graph.py');
const maxUpload = 20 * 1024 * 1024;
const maxAgentRequest = 128 * 1024;
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };
const publicFiles = new Map([['/', path.join('..', '..', 'frontend', 'index.html')], ['/index.html', path.join('..', '..', 'frontend', 'index.html')], ['/app.js', path.join('..', '..', 'frontend', 'app.js')], ['/styles.css', path.join('..', '..', 'frontend', 'styles.css')]]);
const jobs = new Map();
const maxJobHistory = 30;

function updateJob(id, update) {
  if (!id) return;
  const previous = jobs.get(id) || {};
  const now = Date.now();
  const stageStartedAt = update.stage && update.stage !== previous.stage
    ? now
    : previous.stageStartedAt || now;
  // Keep a short activity trail so the UI can show more than the latest line.
  // Consecutive duplicates are skipped to keep the log readable.
  const history = Array.isArray(previous.history) ? previous.history.slice() : [];
  const message = typeof update.message === 'string' ? update.message.trim() : '';
  // Byte-level upload updates have no stage and would flood the log; only
  // record staged progress plus terminal outcomes.
  const recordable = Boolean(update.stage) || update.status === 'failed' || update.status === 'complete';
  if (message && recordable) {
    const last = history[history.length - 1];
    const stage = update.stage || previous.stage || '';
    if (!last || last.message !== message || last.stage !== stage) {
      history.push({
        stage,
        percent: Math.round(Number(update.percent ?? previous.percent) || 0),
        message,
        at: now
      });
      if (history.length > maxJobHistory) history.splice(0, history.length - maxJobHistory);
    }
  }
  jobs.set(id, { ...previous, ...update, history, stageStartedAt, updatedAt: now });
}

// Python loads the project .env for processing; Node checks it too so valid
// file-based config does not produce a misleading startup warning.
function envValue(name) {
  if (process.env[name]) return String(process.env[name]).trim();
  try {
    const contents = fsSync.readFileSync(path.join(project, '.env'), 'utf8');
    const match = contents.match(new RegExp(`^\\s*${name}\\s*=\\s*(.*?)\\s*$`, 'm'));
    return (match?.[1]?.replace(/^['\"]|['\"]$/g, '').trim()) || '';
  } catch { return ''; }
}
function configured(name) {
  const value = envValue(name);
  return Boolean(value) && value !== 'your-account-id' && value !== '<ACCOUNT_ID>';
}
if (!configured('DATABASE_URL')) {
  console.warn('[config] DATABASE_URL is not set — uploads will fail until it is added to the project .env or the environment and the server is restarted.');
}
// Text generation and embeddings both use Cloudflare Workers AI.
if (!configured('CLOUDFLARE_AUTH_TOKEN') && !configured('CLOUDFLARE_API_TOKEN')) {
  console.warn('[config] No Cloudflare API token is set — set CLOUDFLARE_AUTH_TOKEN in the project .env or the environment and restart the server.');
}
if (!configured('CLOUDFLARE_ACCOUNT_ID') && !configured('AGENT_CLOUDFLARE_ACCOUNT_ID')) {
  console.warn('[config] CLOUDFLARE_ACCOUNT_ID is not set — Cloudflare LLM calls will fail until it is added to the project .env or the environment and the server is restarted.');
}

// Locate a Python interpreter: PYTHON wins, then the project's own virtualenv
// (what `uv sync` creates — it has psycopg and the other
// project dependencies), then the user's local install, then the PATH (python3
// first on non-Windows, where a bare 'python' is often absent). A PATH python
// without the project deps is useless for this job.
function findPython() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const candidates = [];
  if (process.platform === 'win32') {
    candidates.push(path.join(project, '.venv', 'Scripts', 'python.exe'));
    candidates.push(path.join(os.homedir(), 'AppData', 'Local', 'Programs', 'Python', 'Python312', 'python.exe'));
  } else {
    candidates.push(path.join(project, '.venv', 'bin', 'python'));
    candidates.push(path.join(project, '.venv', 'bin', 'python3'));
  }
  for (const candidate of candidates) {
    try { if (fsSync.statSync(candidate).isFile()) return candidate; } catch { /* not present */ }
  }
  const names = process.platform === 'win32' ? ['python.exe', 'python3.exe'] : ['python3', 'python'];
  const dirs = (process.env.PATH || '').split(path.delimiter).filter(Boolean);
  for (const name of names) {
    for (const dir of dirs) {
      const candidate = path.join(dir, name);
      try { if (fsSync.statSync(candidate).isFile()) return candidate; } catch { /* not present */ }
    }
  }
  return names[names.length - 1]; // let spawn() surface a clear ENOENT if nothing exists
}

function json(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
}

function storedFile(id, kind, filename, contents) {
  return new Promise((resolve, reject) => {
    const args = [path.join(root, 'stored_files.py'), contents ? 'put' : 'get', id, kind];
    if (contents) args.push(filename);
    const child = spawn(findPython(), args, { cwd: project,
      env: { ...process.env, BACHELOR_PROJECT_DIR: project }, windowsHide: true });
    const output = []; let errorText = '';
    child.stdout.on('data', chunk => output.push(chunk));
    child.stderr.on('data', chunk => { errorText = (errorText + chunk).slice(-2000); });
    child.on('error', reject);
    child.on('close', code => {
      if (code === 0) return resolve(Buffer.concat(output));
      if (code !== 2) console.error('File storage failed:', errorText);
      reject(Object.assign(new Error(code === 2 ? 'Saved file was not found.' : 'File storage is unavailable.'), { status: code === 2 ? 404 : 503 }));
    });
    child.stdin.on('error', () => {});
    child.stdin.end(contents);
  });
}

const validFileId = id => /^[A-Za-z0-9_-]{8,80}$/.test(id);
const fileUrl = (id, kind) => '/api/file?id=' + encodeURIComponent(id) + '&kind=' + kind;

async function readJson(req, maxBytes = maxAgentRequest) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > maxBytes) throw Object.assign(new Error('The request is too large.'), { status: 413 });
    chunks.push(chunk);
  }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
  catch { throw Object.assign(new Error('Send a valid JSON request.'), { status: 400 }); }
}

function runAgentRequest(payload) {
  return new Promise((resolve, reject) => {
    const python = findPython();
    const agent = path.resolve(project, 'src', 'agent');
    const genGraph = path.join(agent, 'gen_graph');
    const env = {
      ...process.env,
      BACHELOR_PROJECT_DIR: project,
      PYTHONPATH: [agent, genGraph, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)
    };
    const child = spawn(python, [path.join(root, 'agent_chat.py')], { cwd: project, env, windowsHide: true });
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => child.kill(), 3 * 60 * 1000);
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', data => { stdout = (stdout + data).slice(-128 * 1024); });
    child.stderr.on('data', data => { stderr = (stderr + data).slice(-4000); });
    child.on('error', error => { clearTimeout(timer); reject(error); });
    child.on('close', code => {
      clearTimeout(timer);
      let result;
      const outputLines = stdout.trim().split(/\r?\n/).reverse();
      for (const line of outputLines) {
        try { result = JSON.parse(line); break; } catch { /* ignore runtime log lines */ }
      }
      if (!result) return reject(new Error(code === null ? 'The agent request timed out.' : 'The agent could not complete the request.'));
      if (code !== 0 || !result.ok) return reject(new Error(result.error || stderr.trim() || 'The agent request failed.'));
      resolve(result);
    });
    child.stdin.end(JSON.stringify(payload));
  });
}

function runGraphImport(filename, contentBase64) {
  return new Promise((resolve, reject) => {
    const python = findPython();
    const agent = path.resolve(project, 'src', 'agent');
    const genGraph = path.join(agent, 'gen_graph');
    const env = { ...process.env, BACHELOR_PROJECT_DIR: project,
      PYTHONPATH: [agent, genGraph, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const child = spawn(python, [path.join(root, 'import_graph.py')], { cwd: project, env, windowsHide: true });
    let stdout = '', stderr = '';
    const timer = setTimeout(() => child.kill(), 3 * 60 * 1000);
    child.stdout.setEncoding('utf8'); child.stderr.setEncoding('utf8');
    child.stdout.on('data', data => { stdout = (stdout + data).slice(-20 * 1024 * 1024); });
    child.stderr.on('data', data => { stderr = (stderr + data).slice(-4000); });
    child.on('error', error => { clearTimeout(timer); reject(error); });
    child.on('close', code => {
      clearTimeout(timer);
      const line = stdout.trim().split(/\r?\n/).reverse().find(item => item.startsWith('{'));
      let result;
      try { result = JSON.parse(line || ''); } catch { return reject(new Error(stderr.trim() || 'The graph importer returned an invalid response.')); }
      if (code !== 0 || !result.ok) return reject(new Error(result.error || stderr.trim() || 'The graph import failed.'));
      resolve(result);
    });
    child.stdin.end(JSON.stringify({ filename, content_base64: contentBase64 }));
  });
}

// Probe PostgreSQL and Neo4j so connection problems appear before an upload.
function databaseStatus() {
  return new Promise(resolve => {
    const check = path.join(root, 'check_database.py');
    if (!fsSync.existsSync(check)) return resolve({ ok: false, error: 'check_database.py is missing from this deployment.' });
    const python = findPython();
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src', 'agent', 'gen_graph'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const child = spawn(python, [check], { cwd: project, env, windowsHide: true });
    let out = '';
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { out += d; });
    child.on('error', () => resolve({ ok: false, error: `Python was not found (${python}). Set PYTHON to the Python executable path.` }));
    child.on('close', code => {
      if (code === 0) return resolve({ ok: true });
      const match = out.match(/DB_ERROR:(.*)/);
      resolve({ ok: false, error: match ? match[1].trim() : 'The database check failed unexpectedly.' });
    });
  });
}

async function processUpload(req, res, url) {
  const requestedJobId = req.headers['x-job-id'];
  const jobId = typeof requestedJobId === 'string' && /^[\w-]{8,80}$/.test(requestedJobId)
    ? requestedJobId
    : crypto.randomUUID();
  updateJob(jobId, { status: 'processing', stage: 'Receiving PDF', percent: 0, message: 'Sending PDF to the server.' });
  const kind = url.searchParams.get('kind');
  const mode = url.searchParams.get('mode') || 'knowledge_graph';
  const name = (url.searchParams.get('name') || '').trim();
  if (!['textbook', 'lecture_notes'].includes(kind)) {
    updateJob(jobId, { status: 'failed', stage: 'Validating upload', error: 'Choose textbook or lecture notes.' });
    return json(res, 400, { error: 'Choose textbook or lecture notes.' });
  }
  if (!['knowledge_graph', 'linear'].includes(mode)) {
    updateJob(jobId, { status: 'failed', stage: 'Validating upload', error: 'Choose knowledge graph or linear reading path.' });
    return json(res, 400, { error: 'Choose knowledge graph or linear reading path.' });
  }
  if (!name || name.length > 80) {
    updateJob(jobId, { status: 'failed', stage: 'Validating upload', error: 'Enter a course name up to 80 characters.' });
    return json(res, 400, { error: 'Enter a course name up to 80 characters.' });
  }
  if (!/^application\/pdf(?:\s*;|$)/i.test(req.headers['content-type'] || '')) {
    updateJob(jobId, { status: 'failed', stage: 'Validating upload', error: 'Upload a PDF file.' });
    return json(res, 415, { error: 'Upload a PDF file.' });
  }

  const chunks = [];
  let size = 0;
  try {
    for await (const chunk of req) {
      size += chunk.length;
      if (size > maxUpload) {
        updateJob(jobId, { status: 'failed', stage: 'Receiving PDF', error: 'The PDF must be smaller than 20 MB.' });
        json(res, 413, { error: 'The PDF must be smaller than 20 MB.' });
        return;
      }
      chunks.push(chunk);
      const expected = Number(req.headers['content-length']);
      if (Number.isFinite(expected) && expected > 0) {
        updateJob(jobId, { percent: Math.min(5, Math.round((size / expected) * 5)), message: `Uploading PDF (${Math.min(size, expected)} of ${expected} bytes).` });
      }
    }
  } catch {
    updateJob(jobId, { status: 'failed', stage: 'Receiving PDF', error: 'Could not receive the uploaded PDF.' });
    return json(res, 400, { error: 'Could not receive the uploaded PDF.' });
  }
  if (!size) {
    updateJob(jobId, { status: 'failed', stage: 'Receiving PDF', error: 'The uploaded PDF is empty.' });
    return json(res, 400, { error: 'The uploaded PDF is empty.' });
  }

  // Keep each upload's source, caches, and checkpoints on disk so a retry can
  // continue from the last completed stage. The content hash prevents a file
  // with the same name and size but different contents from reusing a run.
  const fileName = decodeURIComponent(String(req.headers['x-file-name'] || 'upload.pdf')).slice(0, 255);
  const chatId = String(req.headers['x-chat-id'] || '');
  const fileMetadata = {
    name: fileName,
    size,
    lastModified: String(req.headers['x-file-last-modified'] || ''),
    type: String(req.headers['x-file-type'] || ''),
    kind,
    courseName: name
  };
  const contentHash = crypto.createHash('sha256').update(Buffer.concat(chunks)).digest('hex');
  const fingerprint = crypto.createHash('sha256').update(JSON.stringify({ ...fileMetadata, contentHash })).digest('hex');
  const workdir = path.join(project, '.graph_jobs', fingerprint);
  const input = path.join(workdir, 'upload.pdf');
  // Keep one output file per mode so resuming a knowledge-graph run can never
  // return a previously generated reading-path CSV (or vice versa).
  const output = path.join(workdir, mode === 'linear' ? 'reading_path.csv' : 'graph.csv');
  let resumeState = null;
  try {
    if (!fsSync.existsSync(processor)) {
      updateJob(jobId, { status: 'failed', stage: 'Starting processor', error: 'The graph processor file is missing from this deployment.' });
      return json(res, 500, { error: 'The graph processor file is missing from this deployment.' });
    }
    if (!isProjectDirectory(project)) {
      updateJob(jobId, { status: 'failed', stage: 'Starting processor', error: 'The Bachelor project source folder is missing. Set BACHELOR_PROJECT_DIR to the project folder.' });
      return json(res, 500, { error: 'The Bachelor project source folder is missing. Set BACHELOR_PROJECT_DIR to the project folder.' });
    }
    await fs.mkdir(workdir, { recursive: true });
    const manifestPath = path.join(workdir, 'job.json');
    try { resumeState = JSON.parse(await fs.readFile(manifestPath, 'utf8')); } catch { resumeState = null; }
    const canResume = resumeState?.fingerprint === fingerprint && fsSync.existsSync(input);
    if (!canResume) await fs.writeFile(input, Buffer.concat(chunks));
    const manifest = { fingerprint, metadata: fileMetadata, contentHash, progress: canResume ? resumeState.progress : null, updatedAt: new Date().toISOString() };
    await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2));
    updateJob(jobId, {
      resumed: Boolean(canResume),
      percent: canResume ? Math.max(5, Number(resumeState?.progress?.percent) || 5) : 5,
      stage: canResume ? (resumeState?.progress?.stage || 'Resuming previous run') : 'Starting processor',
      message: canResume ? `This file matches the previous upload. Resuming from ${resumeState?.progress?.stage || 'the last saved checkpoint'}.` : 'PDF received. Checking storage and starting the graph processor.'
    });
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src', 'agent', 'gen_graph'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const python = findPython();
    const result = await new Promise((resolve, reject) => {
      const child = spawn(python, [processor, input, output, '--kind', kind, '--name', name, '--mode', mode], { cwd: project, env, windowsHide: true });
      let stderr = '';
      let stdout = '';
      child.stdout.setEncoding('utf8');
      let stdoutBuffer = '';
      child.stdout.on('data', data => {
        stdout = (stdout + data).slice(-6000);
        stdoutBuffer += data;
        const lines = stdoutBuffer.split(/\r?\n/);
        stdoutBuffer = lines.pop() || '';
        for (const line of lines) {
          try {
            const event = JSON.parse(line);
            if (event.event === 'progress') {
              const progress = { stage: event.stage, percent: Math.max(Number(jobs.get(jobId)?.percent) || 0, 5, Math.min(99, Math.round(event.percent))), message: event.message || event.stage };
              updateJob(jobId, progress);
              manifest.progress = progress;
              manifest.updatedAt = new Date().toISOString();
              try { fsSync.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2)); } catch { /* a progress write must not stop graph processing */ }
            }
          } catch { /* non-JSON output is retained for failure diagnostics */ }
        }
      });
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', data => { stderr = (stderr + data).slice(-6000); });
      const timer = setTimeout(() => child.kill(), 45 * 60 * 1000);
      child.on('error', error => { clearTimeout(timer); reject(Object.assign(error, { processorCommand: python })); });
      child.on('close', code => {
        clearTimeout(timer);
        if (stdoutBuffer.trim()) {
          try {
            const event = JSON.parse(stdoutBuffer);
            if (event.event === 'progress') updateJob(jobId, { stage: event.stage, percent: Math.max(5, Math.min(100, Math.round(event.percent))), message: event.message || event.stage });
          } catch { /* ignore non-JSON output */ }
        }
        resolve({ code, stderr, stdout });
      });
    });
    if (result.code !== 0) {
      const message = result.stderr.trim();
      console.error('Course processing failed:', [result.stdout.trim(), message].filter(Boolean).join('\n'));
      const structured = message.match(/GRAPH_ERROR:(\{[^\r\n]*\})/);
      let detail;
      try { detail = structured ? JSON.parse(structured[1]) : null; } catch { detail = null; }
      const failure = result.code === null
        ? { error: 'Graph generation timed out after 45 minutes. Try a smaller PDF.', stage: 'Processing' }
        : detail ? { error: detail.error, stage: detail.stage } : { error: 'The graph processor stopped unexpectedly. Check the server logs for details.', stage: 'Processing' };
      updateJob(jobId, { status: 'failed', stage: failure.stage, error: failure.error, message: failure.error });
      return json(res, 500, failure);
    }
    const contents = await fs.readFile(output);
    if (!contents.length) {
      updateJob(jobId, { status: 'failed', stage: 'Writing CSV', error: 'The graph processor returned an empty CSV.' });
      return json(res, 500, { error: 'The graph processor returned an empty CSV.' });
    }
    const base = name.normalize('NFKD').replace(/[^\w -]/g, '').trim().replace(/[ -]+/g, '-') || 'course';
    const suffix = mode === 'linear' ? '-reading-path.csv' : '-graph.csv';
    if (validFileId(chatId)) {
      await storedFile(chatId, 'source', fileName, Buffer.concat(chunks));
      await storedFile(chatId, 'result', base + suffix, contents);
    }
    res.writeHead(200, {
      'Content-Type': 'text/csv; charset=utf-8',
      'Content-Disposition': `attachment; filename="${base}${suffix}"`,
      'Content-Length': contents.length,
      'X-Document-Id': contentHash,
      'X-Result-Url': validFileId(chatId) ? fileUrl(chatId, 'result') : '',
      'Access-Control-Expose-Headers': 'X-Document-Id, X-Result-Url',
      'Cache-Control': 'no-store'
    });
    res.end(contents);
    const doneMessage = mode === 'linear'
      ? 'Linear course ready. Start teaching from the roadmap.'
      : 'Graph saved to Neo4j and CSV is ready.';
    updateJob(jobId, { status: 'complete', stage: 'Complete', percent: 100, message: doneMessage });
    manifest.progress = { stage: 'Complete', percent: 100, message: doneMessage };
    manifest.updatedAt = new Date().toISOString();
    await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2));
  } catch (error) {
    console.error('Course processing error:', error);
    if (!res.headersSent) {
      const errorText = error && ['ENOENT', 'EACCES'].includes(error.code)
        ? `Python was not found (${error.processorCommand || process.env.PYTHON || 'python'}). Install Python 3.12 and project dependencies, or set PYTHON to the Python executable path.`
        : 'Could not start graph processing. Check the server logs and project configuration.';
      updateJob(jobId, { status: 'failed', stage: 'Starting processor', error: errorText, message: errorText });
      json(res, 500, { error: errorText, stage: 'Starting processor' });
    }
  } finally { /* persistent workdir holds resumable checkpoints for the next upload */ }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname === '/api/file') {
    const id = url.searchParams.get('id') || '';
    const kind = url.searchParams.get('kind') || '';
    if (!validFileId(id) || !['source', 'result', 'graph_source', 'graph_result'].includes(kind)) return json(res, 400, { error: 'Invalid file request.' });
    if (req.method === 'POST' && kind === 'source') {
      if (!/^application\/pdf(?:\s*;|$)/i.test(req.headers['content-type'] || '')) return json(res, 415, { error: 'Upload a PDF file.' });
      const chunks = []; let size = 0;
      for await (const chunk of req) {
        size += chunk.length;
        if (size > maxUpload) return json(res, 413, { error: 'The PDF must be smaller than 20 MB.' });
        chunks.push(chunk);
      }
      if (!size) return json(res, 400, { error: 'The uploaded PDF is empty.' });
      try {
        const filename = decodeURIComponent(String(req.headers['x-file-name'] || 'upload.pdf')).slice(0, 255).replace(/[\\/"\r\n]/g, '_');
        await storedFile(id, kind, filename, Buffer.concat(chunks));
        return json(res, 200, { url: fileUrl(id, kind) });
      } catch (error) { return json(res, 503, { error: error.message }); }
    }
    if (req.method !== 'GET' && req.method !== 'HEAD') return json(res, 405, { error: 'Use GET to download a saved file.' });
    try {
      const stored = await storedFile(id, kind);
      const separator = stored.indexOf(10);
      if (separator < 0) throw new Error('Saved file is invalid.');
      const filename = Buffer.from(stored.subarray(0, separator).toString(), 'hex').toString('utf8');
      const content = stored.subarray(separator + 1);
      const safeName = filename.replace(/[\\/"\r\n]/g, '_');
      res.writeHead(200, { 'Content-Type': kind.endsWith('source') ? (kind === 'source' ? 'application/pdf' : 'application/octet-stream') : 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename*=UTF-8\'\'' + encodeURIComponent(safeName), 'Content-Length': content.length });
      return res.end(req.method === 'HEAD' ? undefined : content);
    } catch (error) { return json(res, error.status || 503, { error: error.message }); }
  }
  if (url.pathname === '/api/graph-upload') {
    if (req.method !== 'POST') return json(res, 405, { error: 'Use POST to import a graph.' });
    const filename = decodeURIComponent(String(req.headers['x-file-name'] || 'graph.csv')).slice(0, 255);
    const chunks = []; let size = 0;
    try {
      for await (const chunk of req) {
        size += chunk.length;
        if (size > maxUpload) return json(res, 413, { error: 'Graph files must be smaller than 20 MB.' });
        chunks.push(chunk);
      }
      if (!size) return json(res, 400, { error: 'Choose a non-empty graph file.' });
      const contentBase64 = Buffer.concat(chunks).toString('base64');
      const result = await runGraphImport(filename, contentBase64);
      await storedFile(result.document_id, 'graph_source', filename, Buffer.concat(chunks));
      await storedFile(result.document_id, 'graph_result', 'imported-graph.csv', Buffer.from(result.csv));
      const exportDir = path.join(project, '.graph_imports');
      await fs.mkdir(exportDir, { recursive: true });
      await fs.writeFile(path.join(exportDir, `${result.document_id}.csv`), result.csv, 'utf8');
      result.download_url = fileUrl(result.document_id, 'graph_result');
      result.source_url = fileUrl(result.document_id, 'graph_source');
      return json(res, 200, result);
    } catch (error) {
      console.error('Graph import failed:', error);
      return json(res, 500, { error: error.message || 'The graph could not be imported.' });
    }
  }
  if (url.pathname === '/api/graph-download') {
    if (req.method !== 'GET' && req.method !== 'HEAD') return json(res, 405, { error: 'Use GET to download the graph.' });
    const id = url.searchParams.get('id') || '';
    if (!/^[a-f0-9]{64}$/.test(id)) return json(res, 400, { error: 'Invalid graph id.' });
    try {
      const content = await fs.readFile(path.join(project, '.graph_imports', `${id}.csv`));
      res.writeHead(200, { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="imported-graph.csv"' });
      return res.end(req.method === 'HEAD' ? undefined : content);
    } catch { return json(res, 404, { error: 'Imported graph export was not found.' }); }
  }
  if (url.pathname === '/api/agent/chat' || url.pathname === '/api/agent/graph' || url.pathname === '/api/agent/quiz' || url.pathname === '/api/agent/roadmap' || url.pathname === '/api/agent/outline') {
    if (req.method !== 'POST') return json(res, 405, { error: 'Use POST for agent requests.' });
    try {
      const payload = await readJson(req);
      if (typeof payload.document_id !== 'string' || !/^[a-f0-9]{64}$/.test(payload.document_id)) {
        return json(res, 400, { error: 'Select an uploaded document first.' });
      }
      if (!url.pathname.endsWith('/graph') &&
          (typeof payload.chat_id !== 'string' || !/^[A-Za-z0-9_-]{8,80}$/.test(payload.chat_id))) {
        return json(res, 400, { error: 'A valid chat id is required for the learning record.' });
      }
      const request = url.pathname.endsWith('/outline')
        ? { action: 'outline', document_id: payload.document_id, chat_id: payload.chat_id }
        : url.pathname.endsWith('/graph')
          ? { action: 'graph', document_id: payload.document_id }
          : url.pathname.endsWith('/quiz') || url.pathname.endsWith('/roadmap')
            ? { action: payload.action, document_id: payload.document_id, chat_id: payload.chat_id, quiz_id: payload.quiz_id, node_id: payload.node_id, test_id: payload.test_id, chapter: payload.chapter, message: payload.message, answer: payload.answer, answers: payload.answers, unit_id: payload.unit_id, reason: payload.reason, force: payload.force, replace: payload.replace }
            : { document_id: payload.document_id, chat_id: payload.chat_id, messages: payload.messages };
      if (url.pathname.endsWith('/quiz') && !['quiz_generate', 'quiz_submit', 'final_quiz_generate', 'final_quiz_submit'].includes(payload.action)) return json(res, 400, { error: 'Choose a valid quiz action.' });
      if (url.pathname.endsWith('/roadmap') && !['roadmap', 'teach', 'teach_unit', 'teaching_plan', 'expand_atom', 'atom_test', 'atom_submit', 'socratic_test', 'socratic_reply', 'chapter_quiz', 'chapter_submit', 'onboarding_start', 'onboarding_reply', 'onboarding_build', 'skip_opening'].includes(payload.action)) return json(res, 400, { error: 'Choose a valid roadmap action.' });
      const result = await runAgentRequest(request);
      return json(res, 200, result);
    } catch (error) {
      const status = error.status || (/not available to the agent/i.test(error.message) ? 403 : 500);
      return json(res, status, { error: status === 500 ? error.message || 'Agent request failed.' : error.message });
    }
  }
  if (url.pathname === '/api/agent/quiz-report') {
    if (req.method !== 'GET') return json(res, 405, { error: 'Use GET to download the quiz report.' });
    const chatId = url.searchParams.get('chat_id') || '';
    const documentId = url.searchParams.get('document_id') || '';
    if (!/^[A-Za-z0-9_-]{8,80}$/.test(chatId) || !/^[a-f0-9]{64}$/.test(documentId)) return json(res, 400, { error: 'Invalid quiz report request.' });
    const filename = url.searchParams.get('kind') === 'final' ? 'final-quiz.md' : 'quiz.md';
    const report = path.resolve(project, '.agent_chats', chatId, 'documents', documentId, filename);
    try {
      report.startsWith(path.resolve(project, '.agent_chats') + path.sep) || (() => { throw new Error('Invalid path'); })();
      const content = await fs.readFile(report);
      res.writeHead(200, { 'Content-Type': 'text/markdown; charset=utf-8', 'Content-Disposition': `attachment; filename="${filename}"` });
      return res.end(content);
    } catch { return json(res, 404, { error: 'Quiz report is not ready.' }); }
  }
  if (url.pathname === '/api/process') {
    if (req.method !== 'POST') return json(res, 405, { error: 'Use POST to process a PDF.' });
    return processUpload(req, res, url);
  }
  if (url.pathname === '/api/database-status') {
    if (req.method !== 'GET' && req.method !== 'HEAD') return json(res, 405, { error: 'Use GET to check the database.' });
    const status = await databaseStatus();
    return json(res, status.ok ? 200 : 503, status.ok ? { ok: true } : { ok: false, error: status.error });
  }
  if (url.pathname === '/api/progress') {
    if (req.method !== 'GET') return json(res, 405, { error: 'Use GET to check processing progress.' });
    const id = url.searchParams.get('id') || '';
    const progress = jobs.get(id);
    if (!progress) return json(res, 404, { error: 'Processing job was not found.' });
    for (const [key, value] of jobs) if (Date.now() - value.updatedAt > 60 * 60 * 1000) jobs.delete(key);
    return json(res, 200, { ...progress, elapsedSeconds: Math.floor((Date.now() - progress.stageStartedAt) / 1000) });
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') return res.writeHead(405).end('Method not allowed');
  let pathname;
  try { pathname = decodeURIComponent(url.pathname); } catch { return res.writeHead(400).end('Bad request'); }
  const relative = publicFiles.get(pathname);
  if (!relative) return res.writeHead(404).end('Not found');
  const file = path.resolve(root, relative);
  try {
    const contents = await fs.readFile(file);
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' });
    res.end(req.method === 'HEAD' ? undefined : contents);
  } catch {
    res.writeHead(404).end('Not found');
  }
});

const port = Number(process.env.PORT) || 3000;
server.listen(port, '127.0.0.1', () => console.log(`File workspace running at http://localhost:${port}`));
