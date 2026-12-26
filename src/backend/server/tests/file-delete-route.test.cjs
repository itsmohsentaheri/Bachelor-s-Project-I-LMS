const assert = require('node:assert/strict');
const test = require('node:test');
const { createRequestHandler } = require('../http/router');

test('deleting a source PDF calls storage and rejects other file kinds', async () => {
  const calls = [];
  const response = {};
  const handler = createRequestHandler({
    validFileId: id => /^[a-z0-9-]{8,80}$/.test(id),
    storedFile: async (...args) => calls.push(args),
    json: (_res, status, body) => Object.assign(response, { status, body }),
  });
  await handler({ method: 'DELETE', url: '/api/file?id=upload-123&kind=source' }, {});
  assert.equal(response.status, 200);
  assert.deepEqual(calls, [['upload-123', 'source', undefined, undefined, 'delete']]);
  await handler({ method: 'DELETE', url: '/api/file?id=upload-123&kind=result' }, {});
  assert.equal(response.status, 405);
  assert.equal(calls.length, 1);
});
