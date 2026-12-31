const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const vm = require('node:vm');
const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const { createRequestHandler } = require('../http/router');

const project = path.resolve(__dirname, '../../../..');
const python = path.join(project, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const fixture = path.join(__dirname, 'language_agent_fixture.py');
const frontend = fs.readFileSync(path.join(project, 'src/frontend/scripts/learning/course-api.js'), 'utf8');

function runPython(payload, directory, source) {
  return new Promise((resolve, reject) => {
    const agent = path.join(project, 'src/agent');
    const child = spawn(python, [fixture], { env: { ...process.env, BACHELOR_PROJECT_DIR: directory,
      LMS_TEST_SOURCE: source, LMS_LANGUAGE_TEST_LOG: path.join(directory, 'prompts.jsonl'),
      PYTHONPATH: [agent, path.join(agent, 'gen_graph'), path.join(project, 'src/backend/server')].join(path.delimiter) } });
    let stdout = '', stderr = '';
    child.stdout.on('data', data => { stdout += data; });
    child.stderr.on('data', data => { stderr += data; });
    child.on('error', reject);
    child.on('close', () => {
      try { resolve(JSON.parse(stdout.trim().split('\n').at(-1))); }
      catch { reject(new Error(stderr || stdout)); }
    });
    child.stdin.end(JSON.stringify(payload));
  });
}

async function setup(t, source) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'lms-language-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const handler = createRequestHandler({
    readJson: async req => { let body = ''; for await (const chunk of req) body += chunk; return JSON.parse(body); },
    json: (res, status, body) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(body)); },
    runAgentRequest: async payload => {
      const result = await runPython(payload, directory, source);
      if (!result.ok) throw Object.assign(new Error(result.error), result.code ? { code: result.code, status: 409 } : {});
      return result;
    }
  });
  const server = http.createServer(handler);
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const requests = [];
  const context = vm.createContext({ fetch: (url, options) => { requests.push(JSON.parse(options.body)); return fetch(origin + url, options); },
    activeChat: () => ({ id: 'chat-12345', documentId: 'a'.repeat(64) }) });
  vm.runInContext(frontend, context);
  return { directory, context, requests, origin };
}

for (const [source, language, expected] of [
  ['English textbook source', 'fa', 'Persian (فارسی)'],
  ['این یک متن آموزشی فارسی درباره شبکه است', 'en', 'English, regardless']
]) {
  test(`frontend to Python persists ${language} with ${source} and diagnoses in session language`, async t => {
    const { directory, context, requests, origin } = await setup(t, source);
    const plan = await context.roadmapRequest('teaching_plan', { chapter: 'Chapter 1' });
    const unitId = plan.chapters[0].units[0].unit_id;
    const started = await context.roadmapRequest('interactive_start', { unit_id: unitId, language });
    assert.equal(requests.at(-1).language, language);
    assert.equal(started.chapters[0].units[0].interactive.language, language);
    const session = started.chapters[0].units[0].interactive;
    const identity = { session_id: session.session_id, question_id: session.question_id, revision: session.revision, submission_id: 'submission-1' };
    const answered = await context.roadmapRequest('interactive_answer', { unit_id: unitId, answer: 'گرادیان gradient', ...identity });
    assert.equal(answered.chapters[0].units[0].interactive.language, language);
    const repeated = await context.roadmapRequest('interactive_answer', { unit_id: unitId, answer: 'گرادیان gradient', ...identity });
    assert.equal(repeated.chapters[0].units[0].interactive.revision, answered.chapters[0].units[0].interactive.revision);
    const stale = await fetch(origin + '/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'interactive_answer', chat_id: 'chat-12345', document_id: 'a'.repeat(64),
        unit_id: unitId, answer: 'stale', ...identity, submission_id: 'submission-stale' }) });
    assert.equal(stale.status, 409);
    assert.equal((await stale.json()).code, 'interactive_conflict');
    const resumed = await context.roadmapRequest('roadmap');
    assert.equal(resumed.chapters[0].units[0].interactive.language, language);
    const nextSession = resumed.chapters[0].units[0].interactive;
    const nextIdentity = { session_id: nextSession.session_id, question_id: nextSession.question_id, revision: nextSession.revision, submission_id: 'submission-2' };
    const clarified = await context.roadmapRequest('interactive_clarify', { unit_id: unitId, answer: 'میشه توضیح بدید؟', ...nextIdentity });
    const historyResponse = await fetch(origin + '/api/agent/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'chat_history', chat_id: 'chat-12345', document_id: 'a'.repeat(64) }) });
    const history = await historyResponse.json();
    const exchanges = history.messages.filter(message => message.kind?.startsWith('interactive_'));
    assert.deepEqual(exchanges.map(message => [message.role, message.content]), [
      ['assistant', session.question], ['user', 'گرادیان gradient'],
      ['assistant', nextSession.feedback],
      ['assistant', nextSession.question], ['user', 'میشه توضیح بدید؟'],
      ['assistant', clarified.chapters[0].units[0].interactive.feedback],
    ]);
    const prompts = fs.readFileSync(path.join(directory, 'prompts.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
    for (const entry of prompts.filter(row => /Interactive tutor prompt|Interactive diagnosis prompt|course teaching agent/.test(row.system))) {
      assert.ok(entry.system.includes(expected), entry.system);
      assert.ok(!entry.system.includes(language === 'fa' ? 'English, regardless' : 'Persian (فارسی)'));
    }
    assert.ok(prompts.some(row => row.system.includes('Interactive diagnosis prompt')));
    assert.ok(prompts.some(row => row.system.includes('Interactive diagnosis prompt') && row.user.clarification));
    const stored = JSON.parse(fs.readFileSync(path.join(directory, '.agent_chats/chat-12345/documents', 'a'.repeat(64), 'course.json')));
    assert.equal(stored.teaching_units[unitId].interactive.language, language);
    await assert.rejects(context.roadmapRequest('interactive_start', { unit_id: unitId, language: language === 'fa' ? 'en' : 'fa' }), /cannot be changed/);
    await assert.rejects(context.roadmapRequest('interactive_answer', { unit_id: unitId, language: language === 'fa' ? 'en' : 'fa', answer: 'answer', ...nextIdentity }), /cannot be changed/);
  });
}

test('missing language defaults to English and invalid codes are rejected at both boundaries', async t => {
  const { directory, context, origin } = await setup(t, 'English source');
  const plan = await context.roadmapRequest('teaching_plan', { chapter: 'Chapter 1' });
  const unitId = plan.chapters[0].units[0].unit_id;
  const started = await context.roadmapRequest('interactive_start', { unit_id: unitId });
  assert.equal(started.chapters[0].units[0].interactive.language, 'en');
  const request = { action: 'interactive_start', chat_id: 'chat-12345', document_id: 'a'.repeat(64), unit_id: unitId, language: 'xx' };
  const response = await fetch(origin + '/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request) });
  assert.equal(response.status, 400);
  assert.match((await runPython(request, directory, 'English source')).error, /fa or en/);
});

test('lost response survives refresh, process restart and two tabs without duplicate evidence', async t => {
  const { directory, context, origin } = await setup(t, 'English source');
  const plan = await context.roadmapRequest('teaching_plan', { chapter: 'Chapter 1' });
  const unitId = plan.chapters[0].units[0].unit_id;
  const started = await context.roadmapRequest('interactive_start', { unit_id: unitId, language: 'en' });
  const values = new Map();
  const localStorage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
  let drop = true;
  const sent = [];
  function browser(roadmap) {
    const chat = { id: 'chat-12345', documentId: 'a'.repeat(64) };
    const browserContext = vm.createContext({
      localStorage, crypto: { randomUUID }, navigator: { locks: { request: async (key, fn) => fn() } }, activeChat: () => chat, activeChatId: chat.id,
      roadmap, roadmapCache: new Map(), roadmapKey: () => 'course', selectedAtomId: 'a1', selectedUnitId: unitId,
      courseBusy: false, activeCourseAction: null, courseActionError: null, atomResult: null, atomAnswers: [],
      renderCourse() {}, renderRoadmap() {}, errorNotification() {}, async loadAgentHistory() {},
      fetch: async (url, options) => {
        const payload = JSON.parse(options.body); sent.push(payload);
        const response = await fetch(origin + url, options);
        if (drop && payload.action === 'interactive_answer') { drop = false; throw new Error('response lost'); }
        return response;
      },
    });
    vm.runInContext(frontend, browserContext);
    return browserContext;
  }
  const firstTab = browser(started);
  await firstTab.courseAction('interactive_answer', { unit_id: unitId, answer: 'wrong' });
  assert.equal(values.size, 1);
  const initial = sent.at(-1);
  const resumed = await context.roadmapRequest('roadmap');
  assert.equal(resumed.chapters[0].units[0].interactive.revision, initial.revision + 1);
  const tabA = browser(resumed), tabB = browser(resumed);
  await Promise.all([tabA.courseAction('interactive_answer', { unit_id: unitId, answer: 'wrong', retry_pending: true }),
                     tabB.courseAction('interactive_answer', { unit_id: unitId, answer: 'wrong', retry_pending: true })]);
  const retries = sent.filter(request => request.action === 'interactive_answer').slice(1);
  assert.equal(retries.length, 2);
  for (const request of retries) assert.equal(request.submission_id, initial.submission_id);
  const file = path.join(directory, '.agent_chats/chat-12345/documents', 'a'.repeat(64), 'course.json');
  const session = JSON.parse(fs.readFileSync(file)).teaching_units[unitId].interactive;
  assert.equal(session.history.length, 1);
  assert.equal(session.diagnoses['a1:wrong_gradient'].occurrences, 1);
  const prompts = fs.readFileSync(path.join(directory, 'prompts.jsonl'), 'utf8');
  assert.equal((prompts.match(/Interactive diagnosis prompt/g) || []).length, 1);
  assert.equal((prompts.match(/Interactive tutor prompt/g) || []).length, 1);
  const conflict = await fetch(origin + '/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...initial, answer: 'different' }) });
  assert.equal(conflict.status, 409);
  assert.equal((await conflict.json()).code, 'interactive_conflict');
  const oldQuestion = await fetch(origin + '/api/agent/roadmap', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...initial, submission_id: 'different-request', revision: initial.revision + 1, question_id: 'old-question' }) });
  assert.equal(oldQuestion.status, 409);
  assert.equal((await oldQuestion.json()).code, 'interactive_conflict');
  assert.equal(values.size, 0);
});

test('pending identities remain scoped to their original question and a new question gets a new ID', async () => {
  const values = new Map();
  const localStorage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
  const tab = vm.createContext({ localStorage, crypto: { randomUUID }, navigator: { locks: { request: async (key, fn) => fn() } } });
  vm.runInContext(frontend, tab);
  const first = { session_id: 'session-1', question_id: 'question-1', revision: 1, language: 'en' };
  const pending = await tab.prepareInteractiveSubmission('chat', 'doc', 'unit', first, 'interactive_answer', 'wrong', false);
  const later = { ...first, question_id: 'question-2', revision: 3 };
  const retried = await tab.prepareInteractiveSubmission('chat', 'doc', 'unit', later, 'interactive_answer', 'wrong', false);
  assert.equal(retried.question_id, 'question-1');
  assert.equal(retried.revision, 1);
  assert.equal(retried.submission_id, pending.submission_id);
  await assert.rejects(tab.prepareInteractiveSubmission('chat', 'doc', 'unit', later, 'interactive_answer', 'new answer', false), /pending/);
  values.clear();
  const next = await tab.prepareInteractiveSubmission('chat', 'doc', 'unit', later, 'interactive_answer', 'new answer', false);
  assert.equal(next.question_id, 'question-2');
  assert.notEqual(next.submission_id, pending.submission_id);
  const other = await tab.prepareInteractiveSubmission('chat', 'doc', 'unit', { ...later, session_id: 'session-2' }, 'interactive_answer', 'new answer', false);
  assert.notEqual(other.submission_id, next.submission_id);
});

test('network and server failures retain the same pending identity across refresh', async () => {
  const values = new Map();
  const localStorage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
  const chat = { id: 'chat-12345', documentId: 'a'.repeat(64) };
  const session = { session_id: 'session-1', question_id: 'question-1', revision: 1, language: 'en' };
  const roadmap = { chapters: [{ units: [{ unit_id: 'unit-1', interactive: session }] }] };
  const sent = [];
  let attempt = 0;
  function browser() {
    const tab = vm.createContext({ localStorage, crypto: { randomUUID }, navigator: { locks: { request: async (key, fn) => fn() } },
      activeChat: () => chat, activeChatId: chat.id, roadmap, roadmapCache: new Map(), roadmapKey: () => 'course',
      selectedAtomId: 'a1', selectedUnitId: 'unit-1', courseBusy: false, activeCourseAction: null, courseActionError: null,
      renderCourse() {}, renderRoadmap() {}, errorNotification() {},
      fetch: async (url, options) => {
        sent.push(JSON.parse(options.body));
        if (attempt++ === 0) throw new Error('network unavailable');
        return { ok: false, json: async () => ({ error: 'server failed before commit' }) };
      } });
    vm.runInContext(frontend, tab);
    return tab;
  }
  await browser().courseAction('interactive_answer', { unit_id: 'unit-1', answer: 'wrong' });
  await browser().courseAction('interactive_answer', { unit_id: 'unit-1', answer: 'wrong', retry_pending: true });
  assert.equal(sent.length, 2);
  assert.equal(sent[0].submission_id, sent[1].submission_id);
  assert.equal(values.size, 1);
  const unavailable = vm.createContext({ localStorage, crypto: { randomUUID } });
  vm.runInContext(frontend, unavailable);
  await assert.rejects(unavailable.prepareInteractiveSubmission(chat.id, chat.documentId, 'unit-2', session, 'interactive_answer', 'wrong', false), /Web Locks/);
});

test('two tabs coordinate creation of the same pending request', async () => {
  const values = new Map();
  const localStorage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
  let queue = Promise.resolve();
  const navigator = { locks: { request: (key, fn) => { const next = queue.then(fn); queue = next.catch(() => {}); return next; } } };
  function tab() {
    const result = vm.createContext({ localStorage, crypto: { randomUUID }, navigator });
    vm.runInContext(frontend, result);
    return result;
  }
  const session = { session_id: 'session-1', question_id: 'question-1', revision: 1, language: 'en' };
  const [first, second] = await Promise.all([tab().prepareInteractiveSubmission('chat', 'doc', 'unit', session, 'interactive_answer', 'wrong', false),
    tab().prepareInteractiveSubmission('chat', 'doc', 'unit', session, 'interactive_answer', 'wrong', false)]);
  assert.equal(first.submission_id, second.submission_id);
  assert.equal(values.size, 1);
});
