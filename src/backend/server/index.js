const http = require('node:http');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const path = require('node:path');
const os = require('node:os');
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
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };
const publicFiles = new Map([['/', path.join('..', '..', 'frontend', 'index.html')], ['/index.html', path.join('..', '..', 'frontend', 'index.html')], ['/app.js', path.join('..', '..', 'frontend', 'app.js')], ['/styles.css', path.join('..', '..', 'frontend', 'styles.css')]]);

// The graph is built from the chunks in the user's pgvector database and the
// generated knowledge graph is stored in Neo4j, so the server needs
// DATABASE_URL (plus OPENROUTER_API_KEY) before it can process anything — and
// a reachable Neo4j server (NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD /
// NEO4J_DATABASE in the project .env, local defaults bolt://localhost:7687 /
// neo4j / password / neo4j). Warn loudly at startup instead of failing on
// every upload.
for (const name of ['DATABASE_URL', 'OPENROUTER_API_KEY']) {
  if (!process.env[name]) console.warn(`[config] ${name} is not set — uploads will fail until it is added to the project .env or the environment and the server is restarted.`);
}

// Locate a Python interpreter: PYTHON wins, then the project's own virtualenv
// (what `uv sync` creates — it has psycopg, sentence-transformers and the other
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

// One lightweight probe of the chunk store, so the UI can say "database ready"
// instead of the user discovering a bad DATABASE_URL only after an upload.
function databaseStatus() {
  return new Promise(resolve => {
    const check = path.join(root, 'check_database.py');
    if (!fsSync.existsSync(check)) return resolve({ ok: false, error: 'check_database.py is missing from this deployment.' });
    const python = findPython();
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src', 'agent', 'gen_graph'), path.join(project, 'src', 'data'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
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
  const kind = url.searchParams.get('kind');
  const name = (url.searchParams.get('name') || '').trim();
  if (!['textbook', 'lecture_notes'].includes(kind)) return json(res, 400, { error: 'Choose textbook or lecture notes.' });
  if (!name || name.length > 80) return json(res, 400, { error: 'Enter a course name up to 80 characters.' });
  if (!/^application\/pdf(?:\s*;|$)/i.test(req.headers['content-type'] || '')) return json(res, 415, { error: 'Upload a PDF file.' });

  const chunks = [];
  let size = 0;
  try {
    for await (const chunk of req) {
      size += chunk.length;
      if (size > maxUpload) {
        json(res, 413, { error: 'The PDF must be smaller than 20 MB.' });
        return;
      }
      chunks.push(chunk);
    }
  } catch {
    return json(res, 400, { error: 'Could not receive the uploaded PDF.' });
  }
  if (!size) return json(res, 400, { error: 'The uploaded PDF is empty.' });

  const workdir = await fs.mkdtemp(path.join(os.tmpdir(), 'course-outline-'));
  const input = path.join(workdir, 'upload.pdf');
  const output = path.join(workdir, 'graph.csv');
  try {
    if (!fsSync.existsSync(processor)) return json(res, 500, { error: 'The graph processor file is missing from this deployment.' });
    if (!isProjectDirectory(project)) return json(res, 500, { error: 'The Bachelor project source folder is missing. Set BACHELOR_PROJECT_DIR to the project folder.' });
    await fs.writeFile(input, Buffer.concat(chunks), { flag: 'wx' });
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src', 'agent', 'gen_graph'), path.join(project, 'src', 'data'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const python = findPython();
    const result = await new Promise((resolve, reject) => {
      const child = spawn(python, [processor, input, output, '--kind', kind, '--name', name], { cwd: project, env, windowsHide: true });
      let stderr = '';
      child.stdout.resume();
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', data => { stderr = (stderr + data).slice(-6000); });
      const timer = setTimeout(() => child.kill(), 45 * 60 * 1000);
      child.on('error', error => { clearTimeout(timer); reject(Object.assign(error, { processorCommand: python })); });
      child.on('close', code => { clearTimeout(timer); resolve({ code, stderr }); });
    });
    if (result.code !== 0) {
      const message = result.stderr.trim();
      console.error('Course processing failed:', message);
      const structured = message.match(/GRAPH_ERROR:(\{[^\r\n]*\})/);
      let detail;
      try { detail = structured ? JSON.parse(structured[1]) : null; } catch { detail = null; }
      if (result.code === null) return json(res, 500, { error: 'Graph generation timed out after 45 minutes. Try a smaller PDF.', stage: 'Processing' });
      return json(res, 500, detail ? { error: detail.error, stage: detail.stage } : { error: 'The graph processor stopped unexpectedly. Check the server logs for details.', stage: 'Processing' });
    }
    const contents = await fs.readFile(output);
    if (!contents.length) return json(res, 500, { error: 'The graph processor returned an empty CSV.' });
    const base = name.normalize('NFKD').replace(/[^\w -]/g, '').trim().replace(/[ -]+/g, '-') || 'course';
    res.writeHead(200, {
      'Content-Type': 'text/csv; charset=utf-8',
      'Content-Disposition': `attachment; filename="${base}-graph.csv"`,
      'Content-Length': contents.length,
      'Cache-Control': 'no-store'
    });
    res.end(contents);
  } catch (error) {
    console.error('Course processing error:', error);
    if (!res.headersSent) {
      const errorText = error && ['ENOENT', 'EACCES'].includes(error.code)
        ? `Python was not found (${error.processorCommand || process.env.PYTHON || 'python'}). Install Python 3.12 and project dependencies, or set PYTHON to the Python executable path.`
        : 'Could not start graph processing. Check the server logs and project configuration.';
      json(res, 500, { error: errorText, stage: 'Starting processor' });
    }
  } finally {
    await fs.rm(workdir, { recursive: true, force: true }).catch(() => {});
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname === '/api/process') {
    if (req.method !== 'POST') return json(res, 405, { error: 'Use POST to process a PDF.' });
    return processUpload(req, res, url);
  }
  if (url.pathname === '/api/database-status') {
    if (req.method !== 'GET' && req.method !== 'HEAD') return json(res, 405, { error: 'Use GET to check the database.' });
    const status = await databaseStatus();
    return json(res, status.ok ? 200 : 503, status.ok ? { ok: true } : { ok: false, error: status.error });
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
