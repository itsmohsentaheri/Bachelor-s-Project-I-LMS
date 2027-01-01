const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createFrontendDom } = require('./helpers');

test('outline full-course action is styled and opens the course', () => {
  const { window, document } = createFrontendDom();
  document.body.innerHTML = '<p id="roadmap-caption"></p><div id="roadmap-list"></div>';
  let opened = false;
  Object.assign(window, {
    roadmapList: document.getElementById('roadmap-list'), roadmapCaption: document.getElementById('roadmap-caption'),
    activeChat: () => ({ documentId: 'doc' }), cachedOutline: () => ({ topics: [], chapters: [] }),
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.addEventListener('click', action); return button; },
    loadRoadmap: () => { opened = true; }, t: key => key,
  });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/learning/course-api.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderRoadmapPreview()'), source.indexOf('function selectedTeachingLanguage()')));
  window.renderRoadmapPreview();
  const button = document.querySelector('#roadmap-list button');
  assert.equal(button.textContent, 'Open full course');
  assert.equal(button.className, 'btn');
  button.click();
  assert.equal(opened, true);
});
