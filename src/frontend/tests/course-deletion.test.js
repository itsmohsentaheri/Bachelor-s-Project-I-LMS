const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

function setup(responseOk = true) {
  const { window } = new JSDOM('<button id="delete"></button>', { url: 'http://localhost', runScripts: 'outside-only' });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/shell/app-shell.js'), 'utf8');
  const deletion = source.slice(source.indexOf('async function shellDeleteCourse('), source.indexOf('/* ── Context panel'));
  window.confirm = () => true;
  window.fetch = async (_url, request) => {
    window.request = JSON.parse(request.body);
    return { ok: responseOk, json: async () => ({ error: 'storage failed' }) };
  };
  window.eval(`
    let chats = [{id:'chat-one', documentId:'doc'}, {id:'chat-two', documentId:'other'}];
    let savedDocs = [{id:'doc'}, {id:'other'}];
    let uploads = [{id:'chat-one', chatId:'chat-one', result:{documentId:'doc'}}];
    let activeChatId = 'chat-one';
    let courseBusy = false;
    const pendingChats = new Set();
    const roadmapCache = new Map(), graphCache = new Map();
    const shellState = {view:'course'};
    function shellAllChats() { return chats; }
    function shellAllUploads() { return uploads; }
    function shellT(text, values = {}) { return text.replace('{message}', values.message || ''); }
    function deleteStoredFile() { return Promise.resolve(); }
    function errorNotification(message) { window.lastError = message; }
    function activateChat(id) { activeChatId = id; }
    function createChat() { throw new Error('unexpected new chat'); }
    function renderDocumentOptions() {}
    function shellRenderCourseList() {}
  ` + deletion + `
    window.removeCourse = () => shellDeleteCourse({docId:'doc'}, document.getElementById('delete'));
    window.state = () => ({chats, savedDocs, uploads, activeChatId});
  `);
  return window;
}

test('deletes the course and selects another chat', async () => {
  const window = setup();
  await window.removeCourse();
  assert.equal(window.request.document_id, 'doc');
  assert.deepEqual(Array.from(window.request.file_ids), ['chat-one']);
  const state = window.state();
  assert.deepEqual(Array.from(state.chats, item => item.id), ['chat-two']);
  assert.deepEqual(Array.from(state.savedDocs, item => item.id), ['other']);
  assert.equal(state.uploads.length, 0);
  assert.equal(state.activeChatId, 'chat-two');
});

test('keeps workspace entries when backend deletion fails', async () => {
  const window = setup(false);
  await window.removeCourse();
  assert.equal(window.state().chats.length, 2);
  assert.match(window.lastError, /storage failed/);
  assert.equal(window.document.getElementById('delete').disabled, false);
});

test('canceling confirmation does not send a deletion request', async () => {
  const window = setup();
  window.confirm = message => {
    assert.match(message, /Are you sure you want to delete this course/);
    return false;
  };
  await window.removeCourse();
  assert.equal(window.request, undefined);
  assert.equal(window.state().chats.length, 2);
  assert.equal(window.state().uploads.length, 1);
});
