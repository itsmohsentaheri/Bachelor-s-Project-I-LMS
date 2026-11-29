const http = require('node:http');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { spawn } = require('node:child_process');

const root = __dirname;
const bundledProject = path.join(root, 'script', 'Bachelor-s-Project-I-LMS');
const project = process.env.BACHELOR_PROJECT_DIR || (fsSync.existsSync(bundledProject) ? bundledProject : path.resolve(root, '..'));
const processor = path.join(root, 'process_graph.py');
const maxUpload = 20 * 1024 * 1024;
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };
const publicFiles = new Map([['/', 'index.html'], ['/index.html', 'index.html'], ['/app.js', 'app.js'], ['/styles.css', 'styles.css']]);

function json(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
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
    await fs.writeFile(input, Buffer.concat(chunks), { flag: 'wx' });
    const env = { ...process.env, PYTHONPATH: [path.join(project, 'src'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const result = await new Promise((resolve, reject) => {
      const child = spawn(process.env.PYTHON || 'python', [processor, input, output, '--kind', kind, '--name', name], { cwd: project, env, windowsHide: true });
      let stderr = '';
      child.stdout.resume();
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', data => { stderr = (stderr + data).slice(-6000); });
      const timer = setTimeout(() => child.kill(), 45 * 60 * 1000);
      child.on('error', error => { clearTimeout(timer); reject(error); });
      child.on('close', code => { clearTimeout(timer); resolve({ code, stderr }); });
    });
    if (result.code !== 0) {
      const message = result.stderr.trim();
      console.error('Course processing failed:', message);
      return json(res, 500, { error: result.code === null ? 'Graph generation timed out. Try a smaller PDF.' : message.includes('OPENROUTER_API_KEY') ? 'Server processing is not configured with an OpenRouter API key.' : 'Could not build the graph from this PDF. Check the file and server configuration.' });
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
    if (!res.headersSent) json(res, 500, { error: 'Could not start the processor. Install the Python project dependencies and try again.' });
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
