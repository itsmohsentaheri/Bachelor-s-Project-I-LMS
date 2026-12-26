const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const serverSource = fs.readFileSync(path.join(__dirname, '../index.js'), 'utf8');
const requestSource = serverSource.slice(serverSource.indexOf('function runAgentRequest('), serverSource.indexOf('\nfunction runGraphImport('));
const readJsonSource = serverSource.slice(serverSource.indexOf('async function readJson('), serverSource.indexOf('\nfunction runAgentRequest('));

test('preserves Persian answers when HTTP chunks split UTF-8 characters', async () => {
  const context = vm.createContext({ Buffer, maxAgentRequest: 1024 * 1024 });
  vm.runInContext(readJsonSource, context);
  const answer = 'می‌توان گرادیان را در نقطهٔ ۲ محاسبه کرد. 🌱';
  const bytes = Buffer.from(JSON.stringify({ answer }), 'utf8');
  async function* request() {
    for (const byte of bytes) yield Buffer.from([byte]);
  }
  assert.equal((await context.readJson(request())).answer, answer);
});

function runner(output) {
  const context = vm.createContext({
    path, process, setTimeout, clearTimeout, findPython: () => 'python', project: '/project', root: '/server',
    spawn: () => {
      const child = new EventEmitter();
      child.stdout = new PassThrough();
      child.stderr = new PassThrough();
      child.stdin = new PassThrough();
      child.kill = () => process.nextTick(() => child.emit('close', null));
      process.nextTick(() => {
        child.stdout.write(output);
        child.emit('close', 0);
      });
      return child;
    },
  });
  vm.runInContext(requestSource, context);
  return context.runAgentRequest({ action: 'roadmap' });
}

test('preserves roadmap responses larger than 128 KiB', async () => {
  const lesson = 'درس'.repeat(60000);
  const result = await runner(JSON.stringify({ ok: true, lesson }));
  assert.equal(result.lesson, lesson);
});

test('reports an oversized response explicitly', async () => {
  await assert.rejects(runner('x'.repeat(32 * 1024 * 1024 + 1)), /response was too large/);
});
