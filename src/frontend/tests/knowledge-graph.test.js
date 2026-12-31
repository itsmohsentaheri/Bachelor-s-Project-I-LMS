const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const source = fs.readFileSync(path.join(__dirname, '../scripts/graph/viewer.js'), 'utf8');
const i18nSource = fs.readFileSync(path.join(__dirname, '../scripts/core/i18n.js'), 'utf8');
const layoutSource = fs.readFileSync(path.join(__dirname, '../scripts/graph/layout.js'), 'utf8');
const ELK = require('elkjs/lib/elk.bundled');
const settled = () => new Promise(resolve => setTimeout(resolve, 600));
const fixture = { course: 'Course', version: 1, nodes: [
  { id: 'topic:T', type: 'topic', title: 'Topic T' },
  { id: 'a', type: 'atom', title: 'Alpha', topic: 'T', objective: 'Learn A', status: 'complete', score: 90, mastery: 'mastered', in_plan: true, available: true, source_refs: ['page'] },
  { id: 'b', type: 'atom', title: 'Beta', topic: 'T', status: 'not_started', in_plan: true, available: true },
  { id: 'c', type: 'atom', title: 'Gamma', status: 'not_started', in_plan: true, available: false }
], edges: [
  { source: 'a', target: 'topic:T', type: 'IN_TOPIC' },
  { source: 'a', target: 'b', type: 'PREREQUISITE_OF', active: true },
  { source: 'b', target: 'c', type: 'CANDIDATE_PREREQUISITE_OF', active: true }
] };

async function setup(graph = fixture, language = 'en') {
  const dom = new JSDOM(`<html lang="${language}" dir="${language === 'fa' ? 'rtl' : 'ltr'}"><body><p id="graph-caption"></p><div id="graph-content"></div></body></html>`, { runScripts: 'outside-only' });
  const { window } = dom;
  window.activeChat = () => ({ id: 'chat-12345', documentId: 'doc' });
  window.roadmapRequest = async () => ({ graph });
  window.ELK = class { constructor() { this.engine = new ELK(); } layout(graph) { return this.engine.layout(JSON.parse(JSON.stringify(graph))); } };
  window.eval(i18nSource);
  window.setUILanguage(language);
  window.eval(layoutSource);
  window.eval(source);
  await window.knowledgeGraph.load();
  await settled();
  return window;
}

test('graph displays saved Persian learning objectives without the English prefix', async () => {
  const graph = { ...fixture, nodes: fixture.nodes.map(node => node.id === 'a'
    ? { ...node, objective: 'The learner can راه‌حل کمترین مربعات را توضیح دهد.' } : node) };
  const window = await setup(graph, 'fa');
  window.document.querySelector('[data-node-id="a"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  const details = window.document.querySelector('.kg-details').textContent;
  assert.match(details, /هدف یادگیری: یادگیرنده می‌تواند راه‌حل کمترین مربعات را توضیح دهد/);
  assert.doesNotMatch(details, /The learner can/);
  window.close();
});

test('renders a distinct resource connected to its atom with a safe link', async () => {
  const graph = { ...fixture, nodes: [...fixture.nodes, { id: 'resource:r1', type: 'resource', title: 'Further reading', url: 'https://openlibrary.org/works/OL123W' }],
    edges: [...fixture.edges, { source: 'resource:r1', target: 'a', type: 'RESOURCE_FOR' }] };
  const window = await setup(graph);
  const doc = window.document;
  assert.ok(doc.querySelector('[data-node-id="resource:r1"].kg-node-resource'));
  assert.ok(doc.querySelector('.kg-edge-resource'));
  doc.querySelector('[data-node-id="a"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  assert.match(doc.querySelector('.kg-details').textContent, /Further reading/);
  doc.querySelector('[data-node-id="resource:r1"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  assert.equal(doc.querySelector('.kg-details a').href, 'https://openlibrary.org/works/OL123W');
  window.close();
});

test('chapter resources appear in each atom and topic detail with safe links', async () => {
  const sources = [
    { title: 'Chapter book', detail: 'Author', url: 'https://openlibrary.org/works/OL42W' },
    { title: 'Chapter article', url: 'https://en.wikipedia.org/wiki/Graph_theory' },
    { title: 'Unsafe', url: 'javascript:alert(1)' },
    { title: '<img src=x onerror=alert(1)>', url: 'https://example.org/reference' },
  ];
  const graph = { ...fixture, nodes: fixture.nodes.map(node => ['a', 'b'].includes(node.id) ? { ...node, related_resources: sources } : node),
    edges: [...fixture.edges, { source: 'b', target: 'topic:T', type: 'IN_TOPIC' }] };
  const window = await setup(graph, 'fa');
  const doc = window.document;
  for (const id of ['a', 'b', 'topic:T']) {
    doc.querySelector(`[data-node-id="${id}"]`).dispatchEvent(new window.MouseEvent('click'));
    const details = doc.querySelector('.kg-details');
    assert.match(details.textContent, /منابع مرتبط/);
    assert.match(details.textContent, /Chapter book/);
    assert.match(details.textContent, /Chapter article/);
    assert.doesNotMatch(details.textContent, /Unsafe/);
    assert.equal(details.querySelectorAll('a[href="https://openlibrary.org/works/OL42W"]').length, 1);
    assert.equal(details.querySelector('a').target, '_blank');
    assert.equal(details.querySelector('a').rel, 'noopener noreferrer');
    assert.equal(details.querySelector('img'), null);
  }
  doc.querySelector('[data-node-id="c"]').dispatchEvent(new window.MouseEvent('click'));
  assert.doesNotMatch(doc.querySelector('.kg-details').textContent, /Chapter book/);
  window.close();
});

test('renders stored edge types and direction, selection and progress', async () => {
  const window = await setup();
  const doc = window.document;
  assert.equal(doc.querySelectorAll('[data-node-id]').length, 4);
  assert.match(doc.querySelector('.kg-edge-prereq title').textContent, /^a → b$/);
  assert.ok(doc.querySelector('.kg-topic-group'));
  assert.ok(doc.querySelector('.kg-edge-candidate'));
  doc.querySelector('[data-node-id="b"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  assert.ok(doc.querySelector('[data-node-id="a"]').classList.contains('is-prerequisite'));
  assert.ok(doc.querySelector('[data-node-id="c"]').classList.contains('is-dependent'));
  assert.match(doc.querySelector('.kg-details').textContent, /Alpha/);
  doc.querySelector('[data-node-id="a"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  assert.match(doc.querySelector('.kg-details').textContent, /90%/);
  assert.match(doc.querySelector('.kg-details').textContent, /Mastery: Mastered/);
});

test('graph toolbar uses named icons and the wheel zooms in both directions', async () => {
  const window = await setup();
  const canvas = window.document.querySelector('.kg-canvas');
  const zoomIn = canvas.previousElementSibling.querySelector('[aria-label="Zoom in"]');
  assert.equal(zoomIn.textContent, '');
  assert.equal(zoomIn.title, 'Zoom in');
  assert.ok(zoomIn.querySelector('svg'));
  const svg = canvas.querySelector('svg');
  const width = () => parseFloat(svg.style.width);
  const original = width();
  const wheel = deltaY => {
    const event = new window.WheelEvent('wheel', { deltaY, cancelable: true, clientX: 40, clientY: 40 });
    canvas.dispatchEvent(event);
    assert.equal(event.defaultPrevented, true);
  };
  wheel(-100);
  assert.ok(width() > original);
  wheel(100);
  assert.ok(Math.abs(width() - original) < 0.01);
  window.close();
});

test('Learning opens a popup with only the current chat’s documents', async () => {
  const root = path.join(__dirname, '..');
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const { window } = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/#/course' });
  const { document } = window;
  const primary = 'a'.repeat(64), lecture = 'b'.repeat(64), unrelated = 'c'.repeat(64);
  const chatId = 'test-chat';
  const upload = (owner, documentId, name) => ({
    chatId: owner, file: { name, size: 100 }, state: 'Ready to download', result: { documentId, name: 'graph.csv' }
  });
  window.localStorage.setItem('lms-workspace', JSON.stringify({
    chats: [{ id: chatId, documentId: primary, title: 'Test course', messages: [] }],
    documents: [{ id: primary, name: 'Textbook' }, { id: lecture, name: 'Lecture' }, { id: unrelated, name: 'Other course' }],
    uploads: [upload(chatId, primary, 'book.pdf'), upload('another-chat', unrelated, 'other.pdf')]
  }));
  const requests = [];
  window.fetch = async (url, options) => {
    const body = options?.body ? JSON.parse(options.body) : {};
    if (body.action === 'graph_view') requests.push(body);
    return { ok: false, json: async () => ({ error: 'Test response' }) };
  };
  const dialog = document.getElementById('learning-graph-dialog');
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; dialog.dispatchEvent(new window.Event('close')); };
  const scripts = [...html.matchAll(/<script src="\/([^"?]+)(?:\?[^"]*)?"><\/script>/g)]
    .map(match => match[1]).filter(name => !name.includes('elk-api'));
  window.eval(scripts.map(name => fs.readFileSync(path.join(root, name), 'utf8')).join('\n;') +
    '\n;window.addTestUpload = item => uploads.push(item);');
  await new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));

  document.getElementById('graph-toggle').click();
  const select = document.getElementById('learning-graph-document');
  assert.equal(dialog.open, true);
  assert.equal(window.lmsShell.getView(), 'course');
  assert.equal(select.hidden, true);
  assert.deepEqual(Array.from(select.options, option => option.value), [primary]);

  dialog.close();
  window.addTestUpload(upload(chatId, lecture, 'lecture.pdf'));
  document.getElementById('outline-open-graph').click();
  assert.equal(select.hidden, false);
  assert.deepEqual(Array.from(select.options, option => option.value), [primary, lecture]);
  select.value = lecture;
  select.dispatchEvent(new window.Event('change'));
  assert.equal(window.lmsShell.getView(), 'course');
  assert.deepEqual(requests.map(request => [request.chat_id, request.document_id]), [
    [chatId, primary], [chatId, primary], [chatId, lecture]
  ]);
  assert.equal(JSON.parse(window.localStorage.getItem('lms-workspace')).chats[0].documentId, primary);
  dialog.close();
  await Promise.resolve();
  window.close();
});

test('search, type and status filters and RTL labels work', async () => {
  const window = await setup(fixture, 'fa');
  const doc = window.document;
  assert.equal(doc.querySelector('.kg-node-title').getAttribute('direction'), 'rtl');
  const search = doc.querySelector('.kg-search'); search.value = 'Beta'; search.dispatchEvent(new window.Event('input'));
  await settled();
  assert.equal(doc.querySelectorAll('[data-node-id]').length, 1);
  search.value = ''; search.dispatchEvent(new window.Event('input'));
  const type = doc.querySelectorAll('.kg-toolbar select')[1]; type.value = 'atom'; type.dispatchEvent(new window.Event('change'));
  const status = doc.querySelectorAll('.kg-toolbar select')[2]; status.value = 'complete'; status.dispatchEvent(new window.Event('change'));
  await settled();
  assert.equal(doc.querySelectorAll('[data-node-id]').length, 1);
  assert.ok(doc.querySelector('[data-node-id="a"]'));
});

test('chain highlighting, focused views and lesson navigation use stable ids', async () => {
  const window = await setup();
  const doc = window.document;
  doc.querySelector('[data-node-id="c"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  [...doc.querySelectorAll('.kg-details button')].find(button => button.textContent === 'Show prerequisite chain').click();
  await settled();
  assert.ok(doc.querySelector('[data-node-id="a"]').classList.contains('is-prerequisite'));
  const mode = doc.querySelector('.kg-toolbar select'); mode.value = 'connections'; mode.dispatchEvent(new window.Event('change'));
  await settled();
  assert.equal(doc.querySelectorAll('[data-node-id]').length, 3);
  doc.querySelector('[data-node-id="a"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  let opened = null;
  window.roadmap = { document_id: 'doc', atoms: [{ node_id: 'a', locked: false }] };
  window.selectAtom = id => { opened = id; };
  window.saveChatView = () => {};
  window.lmsShell = { setView: view => { assert.equal(view, 'course'); } };
  [...doc.querySelectorAll('.kg-details button')].find(button => button.textContent === 'Open lesson').click();
  assert.equal(opened, 'a');
  assert.equal(doc.documentElement.dir, 'ltr');
});

test('large and malformed graphs are bounded and handled', async () => {
  const nodes = Array.from({ length: 500 }, (_, index) => ({ id: String(index), title: `Atom ${index}`, type: 'atom' }));
  const window = await setup({ nodes: [...nodes, null, {}], edges: [{ source: 'missing', target: '1', type: 'PREREQUISITE_OF' }] });
  assert.equal(window.document.querySelectorAll('[data-node-id]').length, 80);
  assert.equal(window.document.querySelectorAll('.kg-edge').length, 0);
  window.document.querySelector('button[aria-label="Show more"]').click();
  await settled();
  assert.equal(window.document.querySelectorAll('[data-node-id]').length, 160);
  const broken = await setup({ nodes: null, edges: [] });
  assert.match(broken.document.getElementById('graph-content').textContent, /could not be loaded/i);
});

test('layered layout keeps internal routes attached and detects cycles', async () => {
  const graph = { nodes: [
    { id: 'topic', type: 'topic' }, { id: 'a', type: 'atom' }, { id: 'b', type: 'atom' }
  ], edges: [
    { source: 'a', target: 'topic', type: 'IN_TOPIC' },
    { source: 'b', target: 'topic', type: 'IN_TOPIC' },
    { source: 'a', target: 'b', type: 'PREREQUISITE_OF' }
  ] };
  const window = await setup(graph);
  for (const direction of ['ltr', 'rtl']) {
    const result = await window.knowledgeGraphLayout.layout(graph, direction);
    const source = result.positions.get('a'), target = result.positions.get('b');
    const route = result.routes.get(2)[0];
    assert.ok(route[0].x >= source.x && route[0].x <= source.x + 220);
    assert.ok(route[0].y >= source.y && route[0].y <= source.y + 86);
    assert.ok(route.at(-1).x >= target.x && route.at(-1).x <= target.x + 220);
    assert.ok(route.at(-1).y >= target.y && route.at(-1).y <= target.y + 86);
    assert.ok(direction === 'ltr' ? source.x < target.x : source.x > target.x);
    assert.equal(result.cycle, false);
  }
  const cycle = { nodes: graph.nodes, edges: [...graph.edges, { source: 'b', target: 'a', type: 'PREREQUISITE_OF' }] };
  const result = await window.knowledgeGraphLayout.layout(cycle, 'ltr');
  assert.equal(result.cycle, true);
  assert.ok(result.routes.has(2));
  assert.ok(result.routes.has(3));
});

test('dependency and focused modes use unconstrained directed layers', async () => {
  const window = await setup();
  const doc = window.document;
  const mode = doc.querySelector('.kg-toolbar select');
  mode.value = 'dependency'; mode.dispatchEvent(new window.Event('change'));
  await settled();
  assert.equal(doc.querySelectorAll('.kg-topic-group').length, 0);
  assert.equal(doc.querySelectorAll('.kg-node-atom').length, 3);
  assert.equal(doc.querySelectorAll('.kg-edge').length, 2);
  for (const direction of ['ltr', 'rtl']) {
    const graph = { nodes: fixture.nodes.filter(node => node.type === 'atom'), edges: fixture.edges.filter(edge => edge.type !== 'IN_TOPIC') };
    const layout = await window.knowledgeGraphLayout.layout(graph, direction, 'dependency');
    for (const edge of graph.edges) {
      const source = layout.positions.get(edge.source), target = layout.positions.get(edge.target);
      assert.ok(direction === 'ltr' ? source.x < target.x : source.x > target.x);
    }
  }
  doc.querySelector('[data-node-id="c"]').dispatchEvent(new window.MouseEvent('click'));
  await settled();
  mode.value = 'connections'; mode.dispatchEvent(new window.Event('change'));
  await settled();
  assert.equal(doc.querySelectorAll('.kg-node-atom').length, 3);
  assert.ok(doc.querySelector('[data-node-id="a"]').classList.contains('is-prerequisite'));
});
