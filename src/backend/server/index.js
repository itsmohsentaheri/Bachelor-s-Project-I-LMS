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
const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf'
};
const frontend = path.join('..', '..', 'frontend');
const publicFiles = new Map([
  ['/', path.join(frontend, 'index.html')],
  ['/index.html', path.join(frontend, 'index.html')],
  ['/styles.css', path.join(frontend, 'styles.css')],
  ['/scripts/i18n.js', path.join(frontend, 'scripts', 'i18n.js')],
  ['/scripts/workspace-state.js', path.join(frontend, 'scripts', 'workspace-state.js')],
  ['/scripts/chat-and-uploads.js', path.join(frontend, 'scripts', 'chat-and-uploads.js')],
  ['/scripts/course-data.js', path.join(frontend, 'scripts', 'course-data.js')],
  ['/scripts/knowledge-graph.js', path.join(frontend, 'scripts', 'knowledge-graph.js')],
  ['/scripts/knowledge-graph-layout.js', path.join(frontend, 'scripts', 'knowledge-graph-layout.js')],
  ['/scripts/elk-api.js', path.join(frontend, 'node_modules', 'elkjs', 'lib', 'elk-api.js')],
  ['/scripts/elk-worker.min.js', path.join(frontend, 'node_modules', 'elkjs', 'lib', 'elk-worker.min.js')],
  ['/scripts/course-rendering.js', path.join(frontend, 'scripts', 'course-rendering.js')],
  ['/scripts/assessments.js', path.join(frontend, 'scripts', 'assessments.js')],
  ['/scripts/app-events.js', path.join(frontend, 'scripts', 'app-events.js')],
  ['/scripts/app-shell.js', path.join(frontend, 'scripts', 'app-shell.js')],
  ['/scripts/resource-discovery.js', path.join(frontend, 'scripts', 'resource-discovery.js')]
]);
const jobs = new Map();
const runningProcessors = new Map();

function pauseProcessor(id) {
  const processor = runningProcessors.get(id);
  if (!processor || processor.pausing) return false;
  processor.pausing = true;
  processor.child.kill();
  return true;
}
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
  console.warn('[config] DATABASE_URL is not set â€” uploads will fail until it is added to the project .env or the environment and the server is restarted.');
}
// Text generation and embeddings both use Cloudflare Workers AI.
if (!configured('CLOUDFLARE_AUTH_TOKEN') && !configured('CLOUDFLARE_API_TOKEN')) {
  console.warn('[config] No Cloudflare API token is set â€” set CLOUDFLARE_AUTH_TOKEN in the project .env or the environment and restart the server.');
}
if (!configured('CLOUDFLARE_ACCOUNT_ID') && !configured('AGENT_CLOUDFLARE_ACCOUNT_ID')) {
  console.warn('[config] CLOUDFLARE_ACCOUNT_ID is not set â€” Cloudflare LLM calls will fail until it is added to the project .env or the environment and the server is restarted.');
}

// Locate a Python interpreter: PYTHON wins, then the project's own virtualenv
// (what `uv sync` creates â€” it has psycopg and the other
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

function storedFile(id, kind, filename, contents, action) {
  return new Promise((resolve, reject) => {
    const args = [path.join(root, 'stored_files.py'), action || (contents ? 'put' : 'get'), id, kind];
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

function runAgentRequest(payload, script = 'agent_chat.py') {
  return new Promise((resolve, reject) => {
    const python = findPython();
    const agent = path.resolve(project, 'src', 'agent');
    const genGraph = path.join(agent, 'gen_graph');
    const env = {
      ...process.env,
      BACHELOR_PROJECT_DIR: project,
      PYTHONPATH: [agent, genGraph, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)
    };
    const child = spawn(python, [path.join(root, script)], { cwd: project, env, windowsHide: true });
    let stdout = '';
    let stderr = '';
    let outputTooLarge = false;
    const timer = setTimeout(() => child.kill(), 3 * 60 * 1000);
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', data => {
      if (stdout.length + data.length > 32 * 1024 * 1024) {
        outputTooLarge = true;
        child.kill();
        return;
      }
      stdout += data;
    });
    child.stderr.on('data', data => { stderr = (stderr + data).slice(-4000); });
    child.on('error', error => { clearTimeout(timer); reject(error); });
    child.on('close', code => {
      clearTimeout(timer);
      if (outputTooLarge) return reject(new Error('The agent response was too large to process.'));
      let result;
      const outputLines = stdout.trim().split(/\r?\n/).reverse();
      for (const line of outputLines) {
        try { result = JSON.parse(line); break; } catch { /* ignore runtime log lines */ }
      }
      if (!result) return reject(new Error(code === null ? 'The agent request timed out.' : 'The agent could not complete the request.'));
      if (code !== 0 || !result.ok) return reject(Object.assign(new Error(result.error || stderr.trim() || 'The agent request failed.'),
        result.code ? { code: result.code, status: result.code === 'interactive_conflict' ? 409 : 500 } : {}));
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
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; child.kill(); }, 12000);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { out += d; });
    child.on('error', () => {
      clearTimeout(timer);
      resolve({ ok: false, error: `Python was not found (${python}). Set PYTHON to the Python executable path.` });
    });
    child.on('close', code => {
      clearTimeout(timer);
      if (timedOut) return resolve({ ok: false, error: 'Database checks timed out after 12 seconds.' });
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
      graphLogUrl: `/api/graph-log?id=${fingerprint}`,
      percent: canResume ? Math.max(5, Number(resumeState?.progress?.percent) || 5) : 5,
      stage: canResume ? (resumeState?.progress?.stage || 'Resuming previous run') : 'Starting processor',
      message: canResume ? `This file matches the previous upload. Resuming from ${resumeState?.progress?.stage || 'the last saved checkpoint'}.` : 'PDF received. Checking storage and starting the graph processor.'
    });
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src', 'agent', 'gen_graph'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const python = findPython();
    const result = await new Promise((resolve, reject) => {
      const child = spawn(python, [processor, input, output, '--kind', kind, '--name', name, '--mode', mode, '--source-name', fileName], { cwd: project, env, windowsHide: true });
      const running = { child, pausing: false };
      runningProcessors.set(jobId, running);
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
        runningProcessors.delete(jobId);
        clearTimeout(timer);
        if (stdoutBuffer.trim()) {
          try {
            const event = JSON.parse(stdoutBuffer);
            if (event.event === 'progress') updateJob(jobId, { stage: event.stage, percent: Math.max(5, Math.min(100, Math.round(event.percent))), message: event.message || event.stage });
          } catch { /* ignore non-JSON output */ }
        }
        resolve({ code, stderr, stdout, paused: running.pausing });
      });
    });
    if (result.paused) {
      updateJob(jobId, { status: 'paused', stage: 'Paused', message: 'Paused. Resume from the last saved checkpoint.' });
      return json(res, 409, { paused: true, error: 'Paused. Resume from the last saved checkpoint.' });
    }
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
      'X-Graph-Log-Url': `/api/graph-log?id=${fingerprint}`,
      'Access-Control-Expose-Headers': 'X-Document-Id, X-Result-Url, X-Graph-Log-Url',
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

const { createRequestHandler } = require('./routes');
const server = http.createServer(createRequestHandler({
  databaseStatus, fileUrl, fs, jobs, json, maxUpload, processUpload, pauseProcessor,
  project, publicFiles, readJson, root, runAgentRequest, runGraphImport,
  deleteCourse: payload => runAgentRequest(payload, 'delete_course.py'),
  storedFile, types, validFileId
}));

const port = Number(process.env.PORT) || 3000;
server.listen(port, '127.0.0.1', () => console.log(`File workspace running at http://localhost:${port}`));
