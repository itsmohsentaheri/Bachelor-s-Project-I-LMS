const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const FRONTEND_ROOT = path.resolve(__dirname, '..');

function createFrontendDom() {
  const dom = new JSDOM('<!doctype html><html lang="en" dir="ltr"><head></head><body><div id="course-view"></div></body></html>', {
    url: 'http://localhost/',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const { window } = dom;
  const scripts = [
    'scripts/core/i18n.js',
    'vendor/marked.umd.js',
    'vendor/katex/katex.min.js',
    'vendor/purify.min.js',
    'scripts/learning/lesson-rendering.js',
  ];
  for (const script of scripts) {
    window.eval(fs.readFileSync(path.join(FRONTEND_ROOT, script), 'utf8'));
  }
  return { dom, window, document: window.document };
}

function renderMarkdown(markdown) {
  const { window, document } = createFrontendDom();
  const container = document.createElement('div');
  window.appendMarkdown(container, markdown);
  return { window, document, container };
}

function renderInline(text, tagName = 'p') {
  const { window, document } = createFrontendDom();
  const container = document.createElement(tagName);
  window.appendMarkdownInline(container, text);
  return { window, document, container };
}

module.exports = { createFrontendDom, renderMarkdown, renderInline };
