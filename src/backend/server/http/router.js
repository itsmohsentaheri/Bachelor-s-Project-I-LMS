const path = require('node:path');

function createRequestHandler(dependencies) {
  const {
    databaseStatus, deleteCourse, fileUrl, fs, jobs, json, maxUpload, processUpload, pauseProcessor,
    project, publicFiles, readJson, root, runAgentRequest, runGraphImport,
    storedFile, types, validFileId
  } = dependencies;
  return async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    if (url.pathname === '/api/course') {
      if (req.method !== 'DELETE') return json(res, 405, { error: 'Use DELETE to delete a course.' });
      try {
        const payload = await readJson(req);
        if (!/^[a-f0-9]{64}$/.test(payload.document_id || '') || !Array.isArray(payload.file_ids) ||
            payload.file_ids.length > 1000 || payload.file_ids.some(id => typeof id !== 'string' || !validFileId(id))) {
          return json(res, 400, { error: 'Invalid course deletion request.' });
        }
        await deleteCourse(payload);
        return json(res, 200, { ok: true });
      } catch (error) { return json(res, error.status || 500, { error: error.message || 'Could not delete course.' }); }
    }
    if (url.pathname === '/api/file') {
      const id = url.searchParams.get('id') || '';
      const kind = url.searchParams.get('kind') || '';
      if (!validFileId(id) || !['source', 'result', 'graph_source', 'graph_result'].includes(kind)) return json(res, 400, { error: 'Invalid file request.' });
      if (req.method === 'DELETE' && kind === 'source') {
        try {
          await storedFile(id, kind, undefined, undefined, 'delete');
          return json(res, 200, { ok: true });
        } catch (error) { return json(res, error.status || 503, { error: error.message }); }
      }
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
    if (url.pathname === '/api/graph-log') {
      if (req.method !== 'GET' && req.method !== 'HEAD') return json(res, 405, { error: 'Use GET to download the graph log.' });
      const id = url.searchParams.get('id') || '';
      if (!/^[a-f0-9]{64}$/.test(id)) return json(res, 400, { error: 'Invalid graph log id.' });
      const jobRoot = path.resolve(project, '.graph_jobs');
      const logPath = path.resolve(jobRoot, id, 'graph-generation.txt');
      if (!logPath.startsWith(jobRoot + path.sep)) return json(res, 400, { error: 'Invalid graph log path.' });
      try {
        const content = await fs.readFile(logPath);
        res.writeHead(200, {
          'Content-Type': 'text/plain; charset=utf-8',
          'Content-Disposition': `attachment; filename="graph-generation-${id.slice(0, 12)}.txt"`,
          'Content-Length': content.length,
          'Cache-Control': 'no-store'
        });
        return res.end(req.method === 'HEAD' ? undefined : content);
      } catch { return json(res, 404, { error: 'Graph generation log was not found.' }); }
    }
    if (url.pathname === '/api/agent/chat' || url.pathname === '/api/agent/graph' || url.pathname === '/api/agent/quiz' || url.pathname === '/api/agent/roadmap' || url.pathname === '/api/agent/outline') {
      if (req.method !== 'POST') return json(res, 405, { error: 'Use POST for agent requests.' });
      try {
        const payload = await readJson(req);
        if (Object.hasOwn(payload, 'language') && !['fa', 'en'].includes(payload.language)) {
          return json(res, 400, { error: 'Teaching language must be fa or en.' });
        }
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
              ? { action: payload.action, document_id: payload.document_id, chat_id: payload.chat_id, quiz_id: payload.quiz_id, node_id: payload.node_id, resource: payload.resource, test_id: payload.test_id, chapter: payload.chapter, message: payload.message, answer: payload.answer, answers: payload.answers, unit_id: payload.unit_id, reason: payload.reason, force: payload.force, replace: payload.replace, session_id: payload.session_id, question_id: payload.question_id, revision: payload.revision, submission_id: payload.submission_id, ...(Object.hasOwn(payload, 'language') ? { language: payload.language } : {}) }
            : { action: payload.action, document_id: payload.document_id, chat_id: payload.chat_id, messages: payload.messages, message_id: payload.message_id, node_id: payload.node_id, unit_id: payload.unit_id, chapter: payload.chapter, legacy_import: payload.legacy_import, legacy_offset: payload.legacy_offset, legacy_final: payload.legacy_final, ...(Object.hasOwn(payload, 'language') ? { language: payload.language } : {}) };
        if (url.pathname.endsWith('/chat') && payload.action && !['chat_history', 'clear_chat_history', 'question_history'].includes(payload.action)) return json(res, 400, { error: 'Choose a valid chat action.' });
        if (url.pathname.endsWith('/quiz') && !['quiz_generate', 'quiz_submit', 'final_quiz_generate', 'final_quiz_submit'].includes(payload.action)) return json(res, 400, { error: 'Choose a valid quiz action.' });
        if (url.pathname.endsWith('/roadmap') && !['discover_resources', 'add_graph_resource', 'graph_view', 'roadmap', 'teach', 'teach_unit', 'teaching_plan', 'interactive_start', 'interactive_continue', 'interactive_answer', 'interactive_clarify', 'expand_atom', 'atom_test', 'atom_submit', 'socratic_test', 'socratic_reply', 'unit_test', 'unit_submit', 'chapter_quiz', 'chapter_submit', 'onboarding_start', 'onboarding_reply', 'onboarding_build', 'placement_start', 'placement_submit', 'placement_nodes_start', 'placement_nodes_submit', 'skip_opening'].includes(payload.action)) return json(res, 400, { error: 'Choose a valid roadmap action.' });
        const result = await runAgentRequest(request);
        return json(res, 200, result);
      } catch (error) {
        const status = error.status || (/not available to the agent/i.test(error.message) ? 403 : 500);
        return json(res, status, { error: status === 500 ? error.message || 'Agent request failed.' : error.message, ...(error.code === 'interactive_conflict' ? { code: error.code } : {}) });
      }
    }
    if (url.pathname === '/api/agent/learning-progress') {
      if (req.method !== 'GET') return json(res, 405, { error: 'Use GET to download learning progress.' });
      const chatId = url.searchParams.get('chat_id') || '';
      const documentId = url.searchParams.get('document_id') || '';
      if (!/^[A-Za-z0-9_-]{8,80}$/.test(chatId) || !/^[a-f0-9]{64}$/.test(documentId)) return json(res, 400, { error: 'Invalid learning progress request.' });
      const report = path.resolve(project, '.agent_chats', chatId, 'documents', documentId, 'learning-progress.json');
      try {
        const content = await fs.readFile(report);
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Disposition': 'attachment; filename="learning-progress.json"' });
        return res.end(content);
      } catch (error) {
        if (error.code !== 'ENOENT') return json(res, 500, { error: 'Could not read learning progress.' });
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Disposition': 'attachment; filename="learning-progress.json"' });
        return res.end(JSON.stringify({ chat_id: chatId, document_id: documentId, attempts: [] }, null, 2));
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
    if (url.pathname === '/api/process/pause') {
      if (req.method !== 'POST') return json(res, 405, { error: 'Use POST to pause processing.' });
      const id = url.searchParams.get('id') || '';
      if (!pauseProcessor?.(id)) return json(res, 409, { error: 'This job cannot be paused right now.' });
      return json(res, 200, { ok: true });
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
    if (pathname.startsWith('/vendor/')) {
      if (!root) return res.writeHead(404).end('Not found');
      const vendorRoot = path.resolve(root, '..', '..', 'frontend', 'vendor');
      const file = path.resolve(vendorRoot, pathname.slice('/vendor/'.length));
      if (!file.startsWith(vendorRoot + path.sep)) return res.writeHead(404).end('Not found');
      try {
        const contents = await fs.readFile(file);
        res.writeHead(200, {
          'Content-Type': types[path.extname(file)] || 'application/octet-stream',
          'Cache-Control': 'public, max-age=86400'
        });
        res.end(req.method === 'HEAD' ? undefined : contents);
      } catch {
        res.writeHead(404).end('Not found');
      }
      return;
    }
    const relative = publicFiles.get(pathname);
    if (!relative) return res.writeHead(404).end('Not found');
    const file = path.resolve(root, relative);
    try {
      const contents = await fs.readFile(file);
      res.writeHead(200, {
        'Content-Type': types[path.extname(file)] || 'application/octet-stream',
        'Cache-Control': 'no-store'
      });
      res.end(req.method === 'HEAD' ? undefined : contents);
    } catch {
      res.writeHead(404).end('Not found');
    }
  };

}

module.exports = { createRequestHandler };
