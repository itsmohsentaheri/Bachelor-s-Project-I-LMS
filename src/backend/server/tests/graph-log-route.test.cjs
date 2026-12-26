const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { createRequestHandler } = require('../http/router');

test('graph log route downloads the generated text file as an attachment', async t => {
  const project = await fs.mkdtemp(path.join(os.tmpdir(), 'lms-graph-log-'));
  t.after(() => fs.rm(project, { recursive: true, force: true }));
  const fingerprint = 'a'.repeat(64);
  const expected = 'Graph generation process log\n[+00:00:02.125] DB query completed\n';
  const logDirectory = path.join(project, '.graph_jobs', fingerprint);
  await fs.mkdir(logDirectory, { recursive: true });
  await fs.writeFile(path.join(logDirectory, 'graph-generation.txt'), expected, 'utf8');

  const handler = createRequestHandler({
    project,
    fs,
    json(_res, status, body) {
      response.status = status;
      response.body = JSON.stringify(body);
    }
  });
  const response = { status: 0, headers: {}, body: '' };
  const res = {
    writeHead(status, headers) { response.status = status; response.headers = headers; },
    end(body) { response.body = body; }
  };

  await handler({ method: 'GET', url: `/api/graph-log?id=${fingerprint}` }, res);

  assert.equal(response.status, 200);
  assert.equal(response.headers['Content-Type'], 'text/plain; charset=utf-8');
  assert.match(response.headers['Content-Disposition'], /^attachment; filename="graph-generation-/);
  assert.equal(response.body.toString('utf8'), expected);
});
