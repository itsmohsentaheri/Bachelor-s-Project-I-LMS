const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '../../../frontend/index.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
  .map(match => match[1]).find(source => source.includes("fetch('/api/database-status'"));

async function check(fetch, timeout = setTimeout) {
  const status = {};
  const label = { removeAttribute() {} };
  const events = {};
  const window = {};
  vm.runInNewContext(script, {
    window, document: {
      getElementById: id => id === 'db-status-label' ? label : status,
      addEventListener: (type, handler) => { events[type] = handler; }
    }, fetch,
    setTimeout: timeout, clearTimeout, Promise, Error
  });
  await new Promise(resolve => setTimeout(resolve, 20));
  return { status, label, window, events };
}

test('shows connected when both databases are ready', async () => {
  const result = await check(async () => ({ ok: true, json: async () => ({ ok: true }) }));
  assert.equal(result.window.storageReady, true);
  assert.match(result.label.textContent, /Storage \+ Neo4j connected/);
});

test('shows the server error when storage is unavailable', async () => {
  const result = await check(async () => ({ ok: false, json: async () => ({ error: 'Neo4j unavailable' }) }));
  assert.equal(result.window.storageReady, false);
  assert.match(result.label.textContent, /Neo4j unavailable/);
});

test('shows a timeout when the response body stalls', async () => {
  const result = await check(async () => ({ ok: true, json: () => new Promise(() => {}) }), callback => setTimeout(callback, 0));
  assert.equal(result.window.storageReady, false);
  assert.match(result.label.textContent, /timed out/);
  result.window.t = (key, vars) => ({
    'Storage check timed out after 15 seconds.': 'زمان بررسی پایان یافت.',
    'Storage not ready: {message}': `ذخیره‌سازی آماده نیست: ${vars?.message}`
  })[key] || key;
  result.events.uilanguagechange();
  assert.equal(result.label.textContent, 'ذخیره‌سازی آماده نیست: زمان بررسی پایان یافت.');
  assert.equal(result.status.title, result.label.textContent);
});
