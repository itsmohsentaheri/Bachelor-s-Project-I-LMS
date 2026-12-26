const { maxAgentRequest } = require('../config');

function json(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
}

const validFileId = id => /^[A-Za-z0-9_-]{8,80}$/.test(id);
const fileUrl = (id, kind) => '/api/file?id=' + encodeURIComponent(id) + '&kind=' + kind;

async function readJson(req, maxBytes = maxAgentRequest) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > maxBytes) throw Object.assign(new Error('The request is too large.'), { status: 413 });
    chunks.push(chunk);
  }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
  catch { throw Object.assign(new Error('Send a valid JSON request.'), { status: 400 }); }
}

module.exports = { json, readJson, validFileId, fileUrl };
