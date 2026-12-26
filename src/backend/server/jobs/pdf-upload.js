const path = require('node:path');
const fs = require('node:fs/promises');
const fsSync = require('node:fs');
const crypto = require('node:crypto');
const { spawn } = require('node:child_process');
const { findPython, isProjectDirectory, maxUpload, project, root } = require('../config');
const { fileUrl, json, validFileId } = require('../http/request');
const { storedFile } = require('../runtime/python');
const { jobs, runningProcessors, updateJob } = require('./progress');

const processor = path.join(root, 'workers', 'process_graph.py');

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

module.exports = { processUpload };
