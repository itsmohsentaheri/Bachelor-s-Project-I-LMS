const test = require('node:test');
const assert = require('node:assert/strict');
const { createFrontendDom, renderInline } = require('./helpers');

test('mixed Persian text uses RTL even when it begins with English', () => {
  const { container } = renderInline('TCP چیست و چگونه کار می‌کند؟');
  assert.equal(container.dir, 'rtl');
  assert.equal(container.textContent, 'TCP چیست و چگونه کار می‌کند؟');
  assert.equal(container.querySelector('bdi').getAttribute('dir'), 'ltr');
  const { container: english } = renderInline('How does TCP work?');
  assert.equal(english.dir, 'ltr');
});

test('code and formula blocks keep left-to-right direction', () => {
  const { window, document } = createFrontendDom();
  const element = document.createElement('div');
  window.appendMarkdown(element, 'برای `TCP/IP` مقدار را ببینید.\n\n```\nx = 1\n```');
  const paragraph = element.querySelector('p');
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  assert.equal(paragraph.querySelector('code').getAttribute('dir'), 'ltr');
  const pre = element.querySelector('pre');
  assert.equal(pre.getAttribute('dir'), 'ltr');
  assert.equal(pre.textContent, 'x = 1');
});

test('inline dollar math renders left-to-right and code stays literal', () => {
  const { container } = renderInline('نیرو $F=ma$ و `$x$`');
  assert.equal(container.dir, 'rtl');
  const math = container.querySelector('.math-inline');
  const code = container.querySelector('code');
  assert.equal(math.getAttribute('dir'), 'ltr');
  assert.ok(math.querySelector('.katex'));
  assert.equal(code.textContent, '$x$');
  assert.equal(code.getAttribute('dir'), 'ltr');
});

test('Greek math commands render the correct Unicode symbols', () => {
  const { container } = renderInline('مقدار $\\theta + \\alpha + \\beta + \\lambda + \\sigma$');
  const math = container.querySelector('.math-inline');
  assert.equal(math.getAttribute('dir'), 'ltr');
  assert.ok(math.textContent.includes('θ'));
  assert.ok(math.textContent.includes('α'));
  assert.ok(math.textContent.includes('β'));
  assert.ok(math.textContent.includes('λ'));
  assert.ok(math.textContent.includes('σ'));
});

test('interactive lesson start uses the interface language', () => {
  const { window, document } = createFrontendDom();
  const view = document.getElementById('course-view');
  const atom = { node_id: 'a', title: 'Topic', status: 'not_started' };
  const unit = {
    unit_id: 'u', title: 'Unit', status: 'not_started', teaching_depth: 'brief',
    estimated_minutes: 5, atom_ids: ['a'],
  };
  const chapter = { index: 0, title: 'Chapter', units: [unit] };
  const buttons = new Map();
  let submitted;
  Object.assign(window, {
    roadmap: { atoms: [atom], progress: {} }, selectedAtomId: 'a', courseBusy: false,
    courseView: view, courseButton: (label, action) => { buttons.set(label, action); return document.createElement('button'); },
    courseAction: (action, extra) => { submitted = { action, extra }; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {},
    appendNextAtomButton: () => {}, appendChapterQuiz: () => {},
  });
  for (const language of ['fa', 'en']) {
    window.setUILanguage(language);
    window.renderUnitCourse(atom, chapter, unit);
    buttons.get('Start interactive lesson')();
    assert.equal(submitted.action, 'interactive_start');
    assert.equal(submitted.extra.language, language);
  }
});

test('Persian quiz options isolate their English answer markers', () => {
  const { window, document } = createFrontendDom();
  const block = document.createElement('fieldset');
  window.renderAssessmentQuestion(block, {
    question: 'پروتکل TCP چیست؟',
    options: { A: 'انتقال داده', B: 'A test', C: 'گزینه سوم', D: 'گزینه چهارم' },
  }, 0, 'test', [], () => {});
  assert.equal(block.children[0].dir, 'rtl');
  const option = block.children[1];
  assert.equal(option.dir, 'rtl');
  assert.equal(option.children[1].tagName.toLowerCase(), 'bdi');
  assert.equal(option.children[1].dir, 'ltr');
  assert.equal(option.children[2].dir, 'rtl');
  assert.equal(block.children[2].dir, 'ltr');
});
