const path = require('node:path');
const fsSync = require('node:fs');
const { spawn } = require('node:child_process');
const { findPython, project, root } = require('../config');

function storedFile(id, kind, filename, contents, action) {
  return new Promise((resolve, reject) => {
    const args = [path.join(root, 'workers', 'stored_files.py'), action || (contents ? 'put' : 'get'), id, kind];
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

function runAgentRequest(payload, script = 'tutor/agent_chat.py') {
  return new Promise((resolve, reject) => {
    const python = findPython();
    const agent = path.resolve(project, 'src', 'agent');
    const genGraph = path.join(agent, 'gen_graph');
    const env = {
      ...process.env,
      BACHELOR_PROJECT_DIR: project,
      PYTHONPATH: [root, agent, genGraph, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)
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
      PYTHONPATH: [root, agent, genGraph, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
    const child = spawn(python, [path.join(root, 'workers', 'import_graph.py')], { cwd: project, env, windowsHide: true });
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
    const check = path.join(root, 'workers', 'check_database.py');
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

module.exports = { storedFile, runAgentRequest, runGraphImport, databaseStatus };
