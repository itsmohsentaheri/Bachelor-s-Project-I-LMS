const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn } = require('node:child_process');
const { JSDOM } = require('../../../frontend/node_modules/jsdom');
const { createRequestHandler } = require('../http/router');
const { publicFiles, types } = require('../http/assets');

const project = path.resolve(__dirname, '../../../..');
const frontend = path.join(project, 'src/frontend');
const python = path.join(project, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const fixture = path.join(__dirname, 'context_agent_fixture.py');

function runAgent(payload, directory) {
  return new Promise((resolve, reject) => {
    const agent = path.join(project, 'src/agent');
    const child = spawn(python, [fixture], { env: { ...process.env, BACHELOR_PROJECT_DIR: directory,
      PYTHONPATH: [agent, path.join(agent, 'gen_graph'), path.join(project, 'src/backend/server')].join(path.delimiter) } });
    let stdout = '', stderr = '';
    child.stdout.setEncoding('utf8'); child.stderr.setEncoding('utf8');
    child.stdout.on('data', data => { stdout += data; });
    child.stderr.on('data', data => { stderr += data; });
    child.on('error', reject);
    child.on('close', () => {
      try {
        const body = JSON.parse(stdout.trim().split(/\r?\n/).at(-1));
        if (!body.ok) reject(new Error(body.error)); else resolve(body);
      } catch (error) { reject(new Error(stderr || stdout || error.message)); }
    });
    child.stdin.end(JSON.stringify(payload));
  });
}

test('chat form sends $ through HTTP and the Python agent to the model', async t => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'lms-context-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const requests = [];
  const handler = createRequestHandler({
    fs: fs.promises, root: path.join(project, 'src/backend/server'), publicFiles, types,
    readJson: async req => { let body = ''; for await (const chunk of req) body += chunk; return JSON.parse(body); },
    json: (res, status, body) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body)); },
    runAgentRequest: payload => { requests.push(payload); return runAgent(payload, directory); }
  });
  const server = http.createServer(handler);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const html = fs.readFileSync(path.join(frontend, 'index.html'), 'utf8');
  const dom = new JSDOM(html, { url: 'http://localhost/', runScripts: 'outside-only' });
  const { window } = dom;
  t.after(() => window.close());
  window.localStorage.setItem('lms-workspace', JSON.stringify({ activeChatId: 'chat-12345', chats: [
    { id: 'chat-12345', title: 'Course', documentId: 'a'.repeat(64), selectedAtomId: 'atom-1', messages: [] }
  ], documents: [{ id: 'a'.repeat(64), name: 'Course' }] }));
  window.fetch = (url, options) => url === '/api/agent/chat' ? fetch(origin + url, options)
    : Promise.resolve({ ok: false, json: async () => ({ error: 'Unavailable in test' }) });
  const scripts = [...html.matchAll(/<script src="\/([^"?]+)(?:\?[^\"]*)?"><\/script>/g)]
    .map(match => match[1]).filter(name => !name.includes('elk-api'));
  const sources = await Promise.all(scripts.map(async name => {
    const response = await fetch(`${origin}/${name}`);
    assert.equal(response.status, 200, `${name} must be served by the application`);
    return response.text();
  }));
  window.eval(sources.join('\n;'));
  if (window.document.readyState === 'loading') {
    await new Promise(resolve => window.document.addEventListener('DOMContentLoaded', resolve, { once: true }));
  } else {
    window.document.dispatchEvent(new window.Event('DOMContentLoaded'));
  }
  window.document.getElementById('agent-input').value = '$ What did I score on the graph quiz?';
  window.document.getElementById('agent-send').disabled = false;
  window.document.getElementById('agent-form').dispatchEvent(new window.Event('submit', { cancelable: true }));
  for (let index = 0; index < 100 && !window.document.getElementById('agent-messages').textContent.includes('Your quiz score was 35.'); index++) {
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert.match(window.document.getElementById('agent-messages').textContent, /Your quiz score was 35/);
  const chatRequest = requests.find(request => !request.action);
  assert.equal(chatRequest.messages.at(-1).content, '$ What did I score on the graph quiz?');
  assert.equal(chatRequest.node_id, 'atom-1');
  const modelRequest = JSON.parse(fs.readFileSync(path.join(directory, 'model-requests.jsonl'), 'utf8').trim());
  const system = modelRequest.messages[0].content;
  assert.match(system, /Graphs have nodes and edges/);
  assert.match(system, /What is a graph\?/);
  assert.match(system, /Studied graphs/);
  assert.match(system, /"score": 35/);
  assert.match(system, /Trees/);
  assert.match(system, /Compare the selected topic with document order/);
  assert.equal(modelRequest.messages.at(-1).content, '$ What did I score on the graph quiz?');
  assert.equal(modelRequest.model, 'offline-test-model');
  assert.ok(Buffer.byteLength(system, 'utf8') < 16000);
  const saved = await runAgent({ action: 'chat_history', chat_id: 'chat-12345', document_id: 'a'.repeat(64) }, directory);
  assert.equal(saved.messages.length, 2);
  const historyResponse = await fetch(origin + '/api/agent/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'question_history', chat_id: 'chat-12345', document_id: 'a'.repeat(64) }) });
  assert.equal(historyResponse.status, 200);
  const history = await historyResponse.json();
  assert.equal(history.questions[0].question, 'What is a graph?');
  assert.equal(history.questions[0].answer, 'B');
  assert.equal(history.questions[0].correct_answer, 'A');
  const dialog = window.document.getElementById('question-history-dialog');
  dialog.showModal = () => { dialog.open = true; };
  window.document.getElementById('question-history-open').click();
  for (let index = 0; index < 100 && !dialog.textContent.includes('What is a graph?'); index++) {
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  assert.equal(dialog.open, true);
  assert.match(dialog.textContent, /What is a graph\?/);
  assert.match(dialog.textContent, /Your answer: B/);
  assert.match(dialog.textContent, /Correct answer: A/);
  await runAgent({ chat_id: 'chat-12345', document_id: 'a'.repeat(64), node_id: 'atom-1',
    messages: [{ role: 'user', content: 'What about trees?' }] }, directory);
  const records = fs.readFileSync(path.join(directory, 'model-requests.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.ok(records[1].messages.some(message => message.content === '$ What did I score on the graph quiz?'));
  assert.match(records[1].messages[0].content, /Graphs have nodes and edges/);
  assert.equal(records[1].messages.at(-1).content, 'What about trees?');
});
