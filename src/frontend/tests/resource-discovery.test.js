const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

test('adds a discovered resource to the chosen atom', async () => {
  const dom = new JSDOM('<dialog id="resource-discovery-dialog"></dialog><button id="resource-discovery-open"></button><button id="resource-discovery-close"></button><button id="resource-discovery-retry"></button><div id="resource-discovery-results"></div>', { runScripts: 'outside-only', url: 'http://localhost/' });
  const { window } = dom;
  const document = window.document;
  const requests = [];
  window.t = value => value;
  window.uiLanguage = 'en';
  window.activeChat = () => ({ id: 'chat-12345', documentId: 'doc' });
  window.roadmapRequest = async (action, payload) => {
    requests.push({ action, payload });
    if (action === 'discover_resources') return { atoms: [{ node_id: 'a', title: 'Atom A' }, { node_id: 'b', title: 'Atom B' }],
      sources: [{ title: 'Book', kind: 'book', url: 'https://openlibrary.org/works/OL123W', atom_id: 'a' }] };
    return { added: true };
  };
  document.getElementById('resource-discovery-dialog').showModal = () => {};
  window.eval(fs.readFileSync(path.join(__dirname, '../scripts/learning/resource-discovery.js'), 'utf8'));
  document.getElementById('resource-discovery-open').click();
  await new Promise(resolve => setTimeout(resolve, 0));
  const select = document.querySelector('.resource-attach select');
  assert.equal(select.value, 'a');
  select.value = 'b';
  select.dispatchEvent(new window.Event('change'));
  document.querySelector('.resource-attach button').click();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(requests[1].action, 'add_graph_resource');
  assert.equal(requests[1].payload.node_id, 'b');
  assert.equal(requests[1].payload.resource.url, 'https://openlibrary.org/works/OL123W');
  assert.match(document.querySelector('.resource-attach [role=status]').textContent, /Added/);
  window.close();
});
