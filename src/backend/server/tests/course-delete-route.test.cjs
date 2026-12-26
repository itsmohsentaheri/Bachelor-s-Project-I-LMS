const assert = require('node:assert/strict');
const test = require('node:test');
const { createRequestHandler } = require('../http/router');

test('course deletion validates identifiers and delegates to storage', async () => {
  let payload = { document_id: 'a'.repeat(64), file_ids: ['chat-12345'] };
  const calls = [];
  const response = {};
  const handler = createRequestHandler({
    validFileId: id => /^[A-Za-z0-9_-]{8,80}$/.test(id),
    readJson: async () => payload,
    deleteCourse: async value => calls.push(value),
    json: (_res, status, body) => Object.assign(response, { status, body }),
  });
  await handler({ method: 'DELETE', url: '/api/course' }, {});
  assert.equal(response.status, 200);
  assert.equal(calls.length, 1);
  payload = { document_id: '../outside', file_ids: [] };
  await handler({ method: 'DELETE', url: '/api/course' }, {});
  assert.equal(response.status, 400);
  assert.equal(calls.length, 1);
});
