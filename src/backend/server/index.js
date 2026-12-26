const http = require('node:http');
const fs = require('node:fs/promises');
const { maxUpload, project, root, warnMissingConfiguration } = require('./config');
const { publicFiles, types } = require('./http/assets');
const { fileUrl, json, readJson, validFileId } = require('./http/request');
const { createRequestHandler } = require('./http/router');
const { processUpload } = require('./jobs/pdf-upload');
const { jobs, pauseProcessor } = require('./jobs/progress');
const { databaseStatus, runAgentRequest, runGraphImport, storedFile } = require('./runtime/python');

warnMissingConfiguration();
const server = http.createServer(createRequestHandler({
  databaseStatus, fileUrl, fs, jobs, json, maxUpload, processUpload, pauseProcessor,
  project, publicFiles, readJson, root, runAgentRequest, runGraphImport,
  deleteCourse: payload => runAgentRequest(payload, 'workers/delete_course.py'),
  storedFile, types, validFileId
}));

const port = Number(process.env.PORT) || 3000;
server.listen(port, '127.0.0.1', () => console.log(`File workspace running at http://localhost:${port}`));
