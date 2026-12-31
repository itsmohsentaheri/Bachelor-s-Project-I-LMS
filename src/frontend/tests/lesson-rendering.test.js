const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createFrontendDom, renderMarkdown } = require('./helpers');

test('course conversation opens immediately and preserves its draft', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content">Course setup</div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"></div><textarea>draft</textarea></section></div>');
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' } });
  window.syncLessonConversation();
  assert.equal(document.getElementById('course-chat-slot').hidden, false);
  assert.match(document.querySelector('#agent-messages .assistant').textContent, /Course setup/);
  assert.equal(document.querySelector('#course-chat-slot textarea').value, 'draft');
  window.lmsShell.getView = () => 'chat';
  window.syncLessonConversation();
  assert.equal(document.querySelector('#standalone-chat-slot textarea').value, 'draft');
});

test('course content moves into the assistant message stream and returns when leaving', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"><p>Lesson text</p><button>Continue</button></div>');
  document.body.insertAdjacentHTML('beforeend', '<div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"><div class="agent-empty">Empty</div><div class="agent-message user">Question</div></div></section></div>');
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' } });
  const button = document.querySelector('#course-message-content button');
  window.syncLessonConversation();
  assert.equal(document.querySelector('#agent-messages').firstElementChild.textContent, 'Lesson textContinue');
  assert.equal(document.querySelector('#agent-messages .agent-empty'), null);
  assert.equal(document.querySelector('#agent-messages #course-message-content button'), button);
  window.syncLessonConversation();
  assert.equal(document.querySelector('#agent-messages button'), button);
  window.lmsShell.getView = () => 'chat';
  window.syncLessonConversation();
  assert.equal(document.querySelector('#course-message-content button'), button);
  assert.equal(document.getElementById('course-message-content').previousElementSibling.id, 'course-message-placeholder');
  assert.equal(document.querySelector('#agent-messages .agent-lesson-message'), null);
});

test('next topic is offered only after completion and skips completed topics', () => {
  const { window, document } = createFrontendDom();
  const source = fs.readFileSync(path.join(__dirname, '../scripts/learning/course-navigation.js'), 'utf8');
  const start = source.indexOf('function appendNextAtomButton(');
  const end = source.indexOf('function renderAtomNavigator()', start);
  assert.ok(start >= 0 && end > start);
  window.eval(source.slice(start, end));
  const first = { node_id: 'a1', title: 'First', status: 'needs_review', test_history: [{ score: 33 }] };
  const second = { node_id: 'a2', title: 'Second', status: 'not_started', locked: true };
  window.roadmap = { atoms: [first, second] };
  window.courseButton = (label, action) => {
    const button = document.createElement('button'); button.textContent = label; button.addEventListener('click', action); return button;
  };
  let selected;
  window.selectAtom = id => { selected = id; };
  const container = document.createElement('div');
  window.appendNextAtomButton(container, first);
  assert.equal(container.children.length, 0);
  first.status = 'complete';
  window.appendNextAtomButton(container, first);
  assert.equal(container.children.length, 0);
  second.locked = false;
  window.appendNextAtomButton(container, first);
  assert.equal(container.textContent, 'Next atom: Second');
  container.querySelector('button').click();
  assert.equal(selected, 'a2');
});

test('completed interactive lesson does not require a standard test', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'a1', title: 'First', status: 'complete' };
  const unit = { unit_id: 'u1', title: 'Unit', status: 'complete', teaching_depth: 'standard',
    estimated_minutes: 8, atom_ids: ['a1'], lesson: {},
    interactive: { status: 'completed', language: 'en', session_id: 'session', section_index: 0, section_count: 1 } };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  Object.assign(window, {
    courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], progress: {} },
    selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    courseButton: label => { const button = document.createElement('button'); button.textContent = window.t(label); return button; },
    pendingInteractiveSubmission: () => null, appendCourseActionError: () => {},
    renderAtomTestHistory: () => {}, appendNextAtomButton: () => {},
  });
  window.setUILanguage('en');
  window.renderUnitCourse(atom, chapter, unit);
  assert.match(document.querySelector('.course-lesson').textContent, /You can continue to the next topic/);
  assert.ok(![...document.querySelectorAll('button')].some(button => /standard test/i.test(button.textContent)));
});

test('lesson metadata labels use the interface language', () => {
  const { window, document } = createFrontendDom();
  const lesson = {
    teaching_language: 'en',
    sections: [{ title: 'Introduction', atom_ids: ['n_420c9fe547842e0d31c11ec8'], content: 'Example.', source_refs: ['صفحه 4', 'صفحه 34'] }],
    sources: [{ page: 3 }],
  };
  const card = document.createElement('div');
  window.setUILanguage('fa');
  window.renderLesson(card, lesson);
  assert.equal(card.querySelector('.lesson-atoms').textContent, 'آموزش: n_420c9fe547842e0d31c11ec8');
  assert.equal(card.querySelector('.lesson-atoms').dir, 'auto');
  assert.deepEqual([...card.querySelectorAll('.lesson-sources')].map(node => node.textContent), ['منابع: صفحه 4, صفحه 34', 'منابع: صفحه 3']);
  card.replaceChildren();
  window.setUILanguage('en');
  window.renderLesson(card, lesson);
  assert.equal(card.querySelector('.lesson-atoms').textContent, 'Teaches: n_420c9fe547842e0d31c11ec8');
  assert.deepEqual([...card.querySelectorAll('.lesson-sources')].map(node => node.textContent), ['Sources: صفحه 4, صفحه 34', 'Sources: Page 3']);
});

test('saved coverage warnings follow the interface language', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  const lesson = { warnings: ['Teaching coverage is unverified for: n_822807e0458ec7398fd74c4a', 'Other warning'], sections: [] };
  window.setUILanguage('fa');
  window.renderLesson(card, lesson);
  assert.equal(card.querySelector('.lesson-warning').textContent, 'پوشش آموزشی برای این موارد تأیید نشده است: n_822807e0458ec7398fd74c4a Other warning');
  card.replaceChildren();
  window.setUILanguage('en');
  window.renderLesson(card, lesson);
  assert.equal(card.querySelector('.lesson-warning').textContent, 'Teaching coverage is unverified for: n_822807e0458ec7398fd74c4a Other warning');
});

test('unit metadata and progress follow the interface language', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'atom-1', title: 'Networking', status: 'not_started' };
  const unit = {
    unit_id: 'unit-1', title: 'Introduction', status: 'in_progress', teaching_depth: 'standard',
    estimated_minutes: 8, atom_ids: ['atom-1'], optional_enrichment: true,
  };
  const chapter = { index: 0, title: 'Basics', units: [unit], plan: { stale: true } };
  Object.assign(window, {
    courseView: document.getElementById('course-view'),
    roadmap: { atoms: [atom], progress: { units_complete: 0, units_total: 5, atoms_complete: 0, atoms_total: 21 } },
    selectedAtomId: atom.node_id, courseBusy: false, chapterResult: null,
    courseButton: label => { const button = document.createElement('button'); button.textContent = window.t(label); return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {},
  });
  window.setUILanguage('fa');
  window.renderUnitCourse(atom, chapter, unit);
  let card = document.querySelector('.course-card');
  assert.equal(card.querySelector('.depth-badge').textContent, 'استاندارد');
  assert.match(card.querySelector('.unit-meta').textContent, /8 دقیقه/);
  assert.match(card.querySelector('.unit-meta').textContent, /1 مفهوم/);
  assert.equal(card.querySelector('.progress-dual').textContent, 'واحدهای آموزشی: 0 از 5 کامل شد · اتم‌های یادگیری: 0 از 21 فراگرفته شد');
  assert.match(card.querySelector('.quiz-progress').textContent, /فصل 1 · واحد 1 از 1 · در جریان/);
  assert.match(card.querySelector('.atom-chip').textContent, /شروع نشده/);
  document.getElementById('course-view').replaceChildren();
  window.setUILanguage('en');
  window.renderUnitCourse(atom, chapter, unit);
  card = document.querySelector('.course-card');
  assert.match(card.querySelector('.unit-meta').textContent, /Standard8 min1 concept/);
  assert.equal(card.querySelector('.progress-dual').textContent, 'Teaching units: 0/5 completed · Learning atoms: 0/21 mastered');
});

test('Persian paragraphs render RTL with Persian document language', () => {
  const { container } = renderMarkdown('این یک پاراگراف فارسی است.');
  const paragraph = container.querySelector('p');
  assert.ok(paragraph);
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  assert.equal(paragraph.getAttribute('lang'), 'fa');
  assert.equal(paragraph.textContent, 'این یک پاراگراف فارسی است.');
  assert.equal(container.querySelectorAll('bdi').length, 0);
});

test('English paragraphs remain LTR', () => {
  const { container } = renderMarkdown('This is an English paragraph.');
  const paragraph = container.querySelector('p');
  assert.ok(paragraph);
  assert.equal(paragraph.getAttribute('dir'), 'ltr');
  assert.equal(paragraph.getAttribute('lang'), 'en');
  assert.equal(container.querySelectorAll('bdi').length, 0);
});

test('mixed Persian and English technical terms isolate English runs', () => {
  const { container } = renderMarkdown('پروتکل TCP/IP و HTTP/2 را بررسی می‌کنیم.');
  const paragraph = container.querySelector('p');
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  const isolated = [...paragraph.querySelectorAll('bdi')];
  assert.deepEqual(isolated.map(node => node.textContent), ['TCP/IP', 'HTTP/2']);
  assert.ok(isolated.every(node => node.getAttribute('dir') === 'ltr'));
  assert.equal(paragraph.textContent, 'پروتکل TCP/IP و HTTP/2 را بررسی می‌کنیم.');
});

test('multi-word terms and parenthesized identifiers remain single LTR runs', () => {
  const { container } = renderMarkdown('عبارت Covariance Matrix و عدد (n=120) را در نظر بگیرید.');
  const paragraph = container.querySelector('p');
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  const isolated = [...paragraph.querySelectorAll('bdi')];
  assert.deepEqual(isolated.map(node => node.textContent), ['Covariance Matrix', '(n=120)']);
  assert.ok(isolated.every(node => node.getAttribute('dir') === 'ltr'));
  assert.equal(paragraph.textContent, 'عبارت Covariance Matrix و عدد (n=120) را در نظر بگیرید.');
});

test('parentheses, punctuation, and numbers stay in order in RTL text', () => {
  const source = 'پروتکل TCP/IP (نسخه 4) در سال 2024 ارائه شد؟';
  const { container } = renderMarkdown(source);
  const paragraph = container.querySelector('p');
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  assert.equal(paragraph.textContent, source);
  const isolated = [...paragraph.querySelectorAll('bdi')];
  assert.deepEqual(isolated.map(node => node.textContent), ['TCP/IP', '4', '2024']);
  assert.ok(isolated.every(node => node.getAttribute('dir') === 'ltr'));
  assert.ok(paragraph.textContent.includes('(نسخه'));
  assert.ok(paragraph.textContent.endsWith('؟'));
});

test('inline LaTeX renders as isolated LTR mathematics', () => {
  const { container } = renderMarkdown('فرمول $E = mc^2$ و \\(a^2 + b^2 = c^2\\) را ببینید.');
  const paragraph = container.querySelector('p');
  assert.equal(paragraph.getAttribute('dir'), 'rtl');
  const math = [...paragraph.querySelectorAll('.math-inline')];
  assert.equal(math.length, 2);
  for (const node of math) {
    assert.equal(node.getAttribute('dir'), 'ltr');
    assert.ok(node.querySelector('.katex'));
    assert.ok(node.querySelector('math'));
    assert.equal(node.querySelector('math').getAttribute('dir'), 'ltr');
  }
  assert.ok(!paragraph.textContent.includes('$'));
  assert.ok(!paragraph.textContent.includes('\\('));
});

test('display LaTeX renders as block mathematics', () => {
  const { container } = renderMarkdown('$$\n\\frac{a}{b}\n$$\n\n\\[\\sum_{i=1}^{n} x_i\\]');
  const displays = [...container.querySelectorAll('.math-display')];
  assert.equal(displays.length, 2);
  for (const node of displays) {
    assert.equal(node.getAttribute('dir'), 'ltr');
    assert.ok(node.querySelector('.katex-display'));
    assert.ok(node.querySelector('math[display="block"]'));
  }
  assert.ok(!container.textContent.includes('$$'));
  assert.ok(!container.textContent.includes('\\frac'));
  assert.ok(!container.textContent.includes('\\sum'));
});

test('bmatrix and pmatrix render matrices with correct brackets', () => {
  const { container } = renderMarkdown('$$\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}$$\n\n$$\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}$$');
  const displays = [...container.querySelectorAll('.math-display')];
  assert.equal(displays.length, 2);
  for (const node of displays) {
    assert.equal(node.querySelectorAll('mtable').length, 1);
    assert.equal(node.querySelectorAll('mtr').length, 2);
    assert.equal(node.querySelectorAll('mtd').length, 4);
  }
  const bmatrixMath = displays[0].querySelector('math');
  const pmatrixMath = displays[1].querySelector('math');
  assert.ok(bmatrixMath.textContent.includes('['));
  assert.ok(bmatrixMath.textContent.includes(']'));
  assert.ok(pmatrixMath.textContent.includes('('));
  assert.ok(pmatrixMath.textContent.includes(')'));
  assert.ok(!container.textContent.includes('\\begin{bmatrix}'));
  assert.ok(!container.textContent.includes('\\begin{pmatrix}'));
});

test('fractions and nested subscripts/superscripts render as MathML', () => {
  const { container } = renderMarkdown('$$\\frac{x_i^2 + \\alpha_{j}^{k}}{\\sqrt{y}}$$');
  const math = container.querySelector('.math-display math');
  assert.ok(math);
  assert.ok(math.querySelector('mfrac'));
  assert.ok(math.querySelector('msubsup'));
  assert.ok(math.querySelector('msqrt'));
  assert.ok(math.textContent.includes('α'));
  assert.ok(!container.textContent.includes('\\frac'));
  assert.ok(!container.textContent.includes('\\alpha'));
});

test('GFM tables with Persian headers render real table rows and columns', () => {
  const { container } = renderMarkdown('| نام | مقدار |\n| --- | --- |\n| الف | ۱ |\n| ب | ۲ |');
  const table = container.querySelector('table');
  assert.ok(table);
  assert.equal(table.getAttribute('dir'), 'rtl');
  assert.equal(table.querySelectorAll('thead tr').length, 1);
  assert.equal(table.querySelectorAll('thead th').length, 2);
  assert.equal(table.querySelectorAll('tbody tr').length, 2);
  assert.equal(table.querySelectorAll('tbody td').length, 4);
  assert.deepEqual([...table.querySelectorAll('th')].map(cell => cell.textContent), ['نام', 'مقدار']);
  assert.ok(table.closest('.table-scroll'));
});

test('tables containing English terms and formulas isolate both directions', () => {
  const { container } = renderMarkdown('| متغیر | تعریف |\n| --- | --- |\n| $x_i$ | مقدار feature |\n| $\\sigma^2$ | واریانس variance |');
  const table = container.querySelector('table');
  assert.equal(table.getAttribute('dir'), 'rtl');
  assert.equal(table.querySelectorAll('tbody td').length, 4);
  assert.equal(table.querySelectorAll('.math-inline').length, 2);
  assert.ok([...table.querySelectorAll('.math-inline')].every(node => node.getAttribute('dir') === 'ltr'));
  const isolated = [...table.querySelectorAll('td bdi')];
  assert.deepEqual(isolated.map(node => node.textContent), ['feature', 'variance']);
  assert.ok(isolated.every(node => node.getAttribute('dir') === 'ltr'));
  assert.ok(!table.textContent.includes('$'));
  assert.ok(!table.textContent.includes('\\sigma'));
});

test('nested lists and blockquotes render RTL-aware structure', () => {
  const { container } = renderMarkdown('- مورد اول\n  - زیرمورد الف\n  - زیرمورد ب\n- مورد دوم\n\n> نقل قول فارسی با **تأکید** و `code`');
  const outerList = container.querySelector('ul');
  assert.equal(outerList.getAttribute('dir'), 'rtl');
  assert.equal(outerList.querySelectorAll(':scope > li').length, 2);
  const nestedList = outerList.querySelector('li > ul');
  assert.ok(nestedList);
  assert.equal(nestedList.getAttribute('dir'), 'rtl');
  assert.equal(nestedList.querySelectorAll('li').length, 2);
  const quote = container.querySelector('blockquote');
  assert.equal(quote.getAttribute('dir'), 'rtl');
  assert.equal(quote.querySelector('strong').textContent, 'تأکید');
  const code = quote.querySelector('code');
  assert.equal(code.getAttribute('dir'), 'ltr');
  assert.equal(code.textContent, 'code');
});

test('fenced code blocks preserve LaTeX-looking text without math rendering', () => {
  const { container } = renderMarkdown('```latex\n\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}\n$x^2$\n```');
  const pre = container.querySelector('pre');
  assert.ok(pre);
  assert.equal(pre.getAttribute('dir'), 'ltr');
  const code = pre.querySelector('code');
  assert.equal(code.getAttribute('dir'), 'ltr');
  assert.ok(code.textContent.includes('\\begin{bmatrix}'));
  assert.ok(code.textContent.includes('$x^2$'));
  assert.equal(container.querySelectorAll('.katex').length, 0);
  assert.equal(container.querySelectorAll('math').length, 0);
  assert.equal(container.querySelectorAll('.math-display, .math-inline').length, 0);
});

test('structured section.formulas render as display mathematics', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  window.renderLesson(card, {
    teaching_language: 'fa',
    sections: [{
      title: 'فرمول‌ها',
      content: 'متن بخش',
      formulas: ['\\frac{a}{b}', '\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}'],
    }],
  });
  const section = card.querySelector('.lesson-section');
  const formulas = [...section.querySelectorAll('.lesson-formula')];
  assert.equal(formulas.length, 2);
  for (const formula of formulas) {
    assert.equal(formula.getAttribute('dir'), 'ltr');
    assert.ok(formula.classList.contains('math-display'));
    assert.ok(formula.querySelector('.katex'));
    assert.ok(formula.querySelector('math'));
  }
  assert.equal(section.querySelector('pre'), null);
  assert.ok(!section.textContent.includes('\\frac'));
  assert.ok(!section.textContent.includes('\\begin'));
});

test('structured formulas preserve explicitly fenced code without rendering it as math', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  window.renderLesson(card, {
    teaching_language: 'en',
    sections: [{
      title: 'Code',
      content: 'A literal formula example.',
      formulas: ['```latex\n\\frac{a}{b}\n```'],
    }],
  });
  const pre = card.querySelector('.lesson-formula-code');
  assert.ok(pre);
  assert.equal(pre.getAttribute('dir'), 'ltr');
  assert.equal(pre.querySelector('code').textContent, '\\frac{a}{b}');
  assert.equal(card.querySelector('.lesson-formula .katex'), null);
});

test('section.formulas does not duplicate formulas already present in section.content', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  window.renderLesson(card, {
    teaching_language: 'fa',
    sections: [{
      title: 'فرمول‌ها',
      content: 'فرمول اصلی $$\\frac{a}{b}$$ در متن آمده است.',
      formulas: ['\\frac{a}{b}', '\\sqrt{x}'],
    }],
  });
  const section = card.querySelector('.lesson-section');
  assert.equal(section.querySelectorAll('.lesson-formula').length, 1);
  assert.ok(section.querySelector('.lesson-formula msqrt'));
  assert.equal(section.querySelectorAll('.math-display').length, 2);
});

test('legacy saved lessons render without teaching_language or array formulas', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  window.renderLesson(card, {
    format: 'plain',
    title: 'درس قدیمی',
    markdown: 'متن قدیمی با $x^2$ و $$\\frac{1}{2}$$',
  });
  assert.equal(document.documentElement.lang, 'fa');
  assert.equal(document.documentElement.dir, 'rtl');
  assert.ok(card.querySelector('.math-inline'));
  assert.ok(card.querySelector('.math-display'));

  const legacyStructuredCard = document.createElement('div');
  window.renderLesson(legacyStructuredCard, {
    sections: [{
      title: 'بخش',
      content: 'متن بخش قدیمی',
      formulas: '\\Sigma = \\begin{bmatrix} 1 & 0 \\\\ 0 & 1 \\end{bmatrix}',
    }],
  });
  assert.equal(legacyStructuredCard.querySelectorAll('.lesson-formula').length, 1);
  assert.ok(legacyStructuredCard.querySelector('.lesson-formula mtable'));

  const legacyContentCard = document.createElement('div');
  window.renderLesson(legacyContentCard, { content: 'متن ذخیره‌شده قدیمی با $y^2$' });
  assert.ok(legacyContentCard.querySelector('.math-inline'));
});

test('English lessons remain LTR with correct tables, math, and terms', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  window.renderLesson(card, {
    teaching_language: 'en',
    introduction: 'This is an English lesson.',
    sections: [{
      title: 'Overview',
      content: 'Use $E = mc^2$ and the term **energy**.\n\n| Term | Meaning |\n| --- | --- |\n| mass | مقدار ماده |\n| energy | energy |',
      formulas: ['E = mc^2', 'F = ma'],
    }],
  });
  assert.equal(document.documentElement.lang, 'en');
  assert.equal(document.documentElement.dir, 'ltr');
  const box = card.querySelector('.course-lesson');
  assert.equal(box.getAttribute('dir'), 'ltr');
  const paragraphs = [...card.querySelectorAll('p')];
  assert.ok(paragraphs.length > 0);
  assert.ok(paragraphs.every(paragraph => paragraph.getAttribute('dir') === 'ltr'));
  const table = card.querySelector('table');
  assert.equal(table.getAttribute('dir'), 'ltr');
  assert.equal(table.querySelectorAll('tbody tr').length, 2);
  assert.equal(card.querySelectorAll('.math-inline').length, 1);
  assert.equal(card.querySelectorAll('.lesson-formula').length, 1);
  assert.ok(card.querySelector('.lesson-formula').textContent.includes('F'));
  assert.equal(card.querySelectorAll('bdi').length, 0);
});

test('model-generated HTML and unsafe links are neutralized', () => {
  const { window, container } = renderMarkdown('<script>window.pwned = true</script>\n\n<img src=x onerror="window.pwned = true">\n\n[bad](javascript:alert(1))\n\n[good](https://example.com)');
  assert.equal(window.pwned, undefined);
  assert.equal(container.querySelectorAll('script').length, 0);
  assert.equal(container.querySelectorAll('img').length, 0);
  assert.equal(container.querySelectorAll('a[href^="javascript:"]').length, 0);
  const links = [...container.querySelectorAll('a')];
  assert.equal(links.length, 1);
  assert.equal(links[0].getAttribute('href'), 'https://example.com');
  assert.equal(links[0].getAttribute('dir'), 'auto');
});

test('renderLesson sets document language and direction for the active lesson', () => {
  const { window, document } = createFrontendDom();
  const persianCard = document.createElement('div');
  window.renderLesson(persianCard, { teaching_language: 'fa', sections: [{ title: 'عنوان', content: 'متن' }] });
  assert.equal(document.documentElement.lang, 'fa');
  assert.equal(document.documentElement.dir, 'rtl');
  const englishCard = document.createElement('div');
  window.renderLesson(englishCard, { teaching_language: 'en', sections: [{ title: 'Title', content: 'Text' }] });
  assert.equal(document.documentElement.lang, 'en');
  assert.equal(document.documentElement.dir, 'ltr');
});

test('structured lesson diagnostics follow the interface language', () => {
  const { window, document } = createFrontendDom();
  const card = document.createElement('div');
  const lesson = {
    diagnostics: [
      { code: 'citation_invalid', atoms: ['n1'] },
      { code: 'semantic_ungrounded', atoms: ['n1'] },
    ],
    sections: [],
  };
  window.setUILanguage('fa');
  window.renderLesson(card, lesson);
  assert.match(card.querySelector('.lesson-warning').textContent, /صفحه‌ای ارجاع/);
  assert.match(card.querySelector('.lesson-warning').textContent, /پشتیبانی نمی‌شود/);
  card.replaceChildren();
  window.setUILanguage('en');
  window.renderLesson(card, lesson);
  assert.match(card.querySelector('.lesson-warning').textContent, /page that was not supplied/);
  assert.match(card.querySelector('.lesson-warning').textContent, /not supported by the supplied source passages/);
});
