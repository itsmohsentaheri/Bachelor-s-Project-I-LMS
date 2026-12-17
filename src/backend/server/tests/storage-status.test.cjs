const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '../../../frontend/index.html'), 'utf8');
const script = html.match(/<p id="db-status"[^>]*>.*?<\/p>\s*<script>([\s\S]*?)<\/script>/)[1];

async function check(fetch, timeout = setTimeout) {
  const status = {};
  const window = {};
  vm.runInNewContext(script, {
    window, document: { getElementById: () => status }, fetch,
    setTimeout: timeout, clearTimeout, Promise, Error
  });
  await new Promise(resolve => setTimeout(resolve, 20));
  return { status, window };
}

test('shows connected when both databases are ready', async () => {
  const result = await check(async () => ({ ok: true, json: async () => ({ ok: true }) }));
  assert.equal(result.window.storageReady, true);
  assert.match(result.status.textContent, /PostgreSQL \+ Neo4j connected/);
});

test('shows the server error when storage is unavailable', async () => {
  const result = await check(async () => ({ ok: false, json: async () => ({ error: 'Neo4j unavailable' }) }));
  assert.equal(result.window.storageReady, false);
  assert.match(result.status.textContent, /Neo4j unavailable/);
});

test('shows a timeout when the response body stalls', async () => {
  const result = await check(async () => ({ ok: true, json: () => new Promise(() => {}) }), callback => setTimeout(callback, 0));
  assert.equal(result.window.storageReady, false);
  assert.match(result.status.textContent, /timed out/);
});
