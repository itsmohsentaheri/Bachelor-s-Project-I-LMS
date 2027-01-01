const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createFrontendDom } = require('./helpers');

test('atom help keeps the lesson visible and sends the chosen atom context', async () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-content">Lesson</div><aside id="course-chat-slot" hidden><div id="course-chat-context"></div></aside><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"></div><form id="agent-form"><textarea id="agent-input"></textarea><button id="agent-send"></button></form></section></div>');
  const chat = { id: 'chat-12345', documentId: 'doc', messages: [] };
  let sent;
  let resolveRequest;
  const request = new Promise(resolve => { resolveRequest = resolve; });
  Object.assign(window, {
    activeChat: () => chat, activeChatId: chat.id, lmsShell: { getView: () => 'course' },
    roadmap: { atoms: [{ node_id: 'a1', title: 'First' }, { node_id: 'a2', title: 'Second', unit_id: 'u2' }] },
    selectedAtomId: 'a1', selectedUnitId: 'u1', agentForm: document.getElementById('agent-form'),
    agentInput: document.getElementById('agent-input'), agentSend: document.getElementById('agent-send'),
    pendingChats: new Set(), courseBusy: false, saveWorkspace: () => {}, renderChats: () => {},
    renderAgentMessages: () => {}, loadAgentHistory: () => true, errorNotification: () => {},
    fetch: async (url, options) => { sent = JSON.parse(options.body); resolveRequest(); return { ok: true, json: async () => ({ reply: 'Answer' }) }; },
  });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/shell/app-events.js'), 'utf8');
  window.eval(source.slice(source.indexOf("agentForm.addEventListener('submit'"), source.indexOf("agentInput.addEventListener('keydown'")));
  window.openAtomHelp('a2');
  assert.equal(document.getElementById('course-chat-slot').hidden, false);
  assert.equal(document.getElementById('course-chat-context').textContent, 'Second');
  assert.equal(document.getElementById('course-message-content').textContent, 'Lesson');
  window.agentInput.value = 'Explain this';
  window.agentForm.dispatchEvent(new window.Event('submit', { cancelable: true }));
  await request;
  assert.equal(sent.messages[0].content, '$2 Explain this');
  assert.equal(sent.node_id, 'a2');
  assert.equal(sent.unit_id, 'u2');
});

test('failed chat requests restore the question for editing and retry', async () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<form id="agent-form"><textarea id="agent-input"></textarea><button id="agent-send"></button></form>');
  const chat = { id: 'chat-12345', documentId: 'doc', messages: [], draft: '' };
  let finish;
  const completed = new Promise(resolve => { finish = resolve; });
  Object.assign(window, {
    activeChat: () => chat, activeChatId: chat.id, lmsShell: { getView: () => 'chat', onActiveChatChanged: finish },
    roadmap: { atoms: [] }, selectedAtomId: null, selectedUnitId: null,
    agentForm: document.getElementById('agent-form'), agentInput: document.getElementById('agent-input'),
    agentSend: document.getElementById('agent-send'), pendingChats: new Set(), courseBusy: false,
    saveWorkspace: () => {}, renderChats: () => {}, renderAgentMessages: () => {}, loadAgentHistory: () => true,
    errorNotification: () => {}, fetch: async () => { throw new Error('Offline'); },
  });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/shell/app-events.js'), 'utf8');
  window.eval(source.slice(source.indexOf("agentForm.addEventListener('submit'"), source.indexOf("agentInput.addEventListener('keydown'")));
  window.agentInput.value = 'Explain the last example';
  window.agentForm.dispatchEvent(new window.Event('submit', { cancelable: true }));
  await completed;
  assert.equal(window.agentInput.value, 'Explain the last example');
  assert.equal(chat.draft, 'Explain the last example');
  assert.match(chat.messages.at(-1).content, /Offline/);
  assert.equal(window.pendingChats.size, 0);
});

test('chat exposes sending status and restores its send control', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<form id="agent-form"><div id="agent-messages"></div><button id="agent-send"></button></form><select id="agent-document"></select><button id="chat-clear"></button>');
  const chat = { id: 'chat', documentId: 'doc', messages: [{ role: 'user', content: 'Why?' }] };
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'),
    pendingChats: new Set([chat.id]), lmsShell: { getView: () => 'chat' }, renderLearningStart: () => {} });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  window.renderAgentMessages();
  assert.equal(window.agentSend.disabled, true);
  assert.equal(window.agentSend.textContent, 'Sending…');
  assert.equal(document.getElementById('agent-form').getAttribute('aria-busy'), 'true');
  assert.ok(document.querySelector('.message-status[role="status"]'));
  window.pendingChats.clear();
  window.renderAgentMessages();
  assert.equal(window.agentSend.disabled, false);
  assert.equal(window.agentSend.textContent, 'Send');
  assert.equal(document.getElementById('agent-form').getAttribute('aria-busy'), 'false');
});
