const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

function setup() {
  const dom = new JSDOM('<nav id="chat-list"></nav>', { url: 'http://localhost', runScripts: 'outside-only' });
  const { window } = dom;
  window.t = (text, values = {}) => text.replace('{title}', values.title || '');
  window.confirm = () => true;
  window.eval(`
    let chats = [{ id: 'one', title: 'First', messages: [] }, { id: 'two', title: 'Second', messages: [] }];
    let activeChatId = 'one';
    let uploads = [];
    let courseBusy = false;
    const pendingChats = new Set();
    const chatList = document.getElementById('chat-list');
    function saveWorkspace() { localStorage.setItem('chats', JSON.stringify(chats)); }
    function activateChat(id) { activeChatId = id; saveWorkspace(); renderChats(); }
    function createChat() { chats.push({ id: 'new', title: 'New chat' }); activeChatId = 'new'; saveWorkspace(); renderChats(); }
    function errorNotification(message) { window.lastError = message; }
  ` + fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8').split('function renderAgentMessages()')[0] + `
    window.currentChatId = () => activeChatId;
    window.markPending = id => pendingChats.add(id);
  `);
  window.eval('renderChats()');
  return window;
}

test('deleting chats from the actions menu updates the list and persisted state', () => {
  const window = setup();
  const actions = window.document.querySelector('[aria-label="Actions for First"]');
  assert.equal(actions.getAttribute('aria-expanded'), 'false');
  actions.click();
  assert.equal(actions.getAttribute('aria-expanded'), 'true');
  window.document.querySelector('[aria-label="Delete chat: First"]').click();
  assert.equal(window.currentChatId(), 'two');
  assert.deepEqual(JSON.parse(window.localStorage.getItem('chats')).map(chat => chat.id), ['two']);
  window.document.querySelector('[aria-label="Actions for Second"]').click();
  window.document.querySelector('[aria-label="Delete chat: Second"]').click();
  assert.equal(window.currentChatId(), 'new');
  assert.deepEqual(JSON.parse(window.localStorage.getItem('chats')).map(chat => chat.id), ['new']);
});

test('cancellation and ongoing activity leave the chat intact', () => {
  const window = setup();
  window.confirm = () => false;
  window.document.querySelector('[aria-label="Delete chat: Second"]').click();
  assert.equal(window.document.querySelectorAll('.chat-item').length, 2);
  window.confirm = () => true;
  window.markPending('two');
  window.document.querySelector('[aria-label="Delete chat: Second"]').click();
  assert.equal(window.document.querySelectorAll('.chat-item').length, 2);
  assert.match(window.lastError, /activity/);
});
