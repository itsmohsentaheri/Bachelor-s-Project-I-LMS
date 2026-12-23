const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const FRONTEND_ROOT = path.resolve(__dirname, '..');

function createI18nDom(storage = {}) {
  const dom = new JSDOM(
    '<!doctype html><html lang="en" dir="ltr"><head></head>'
    + '<body>'
    + '<button id="language-toggle" type="button"><span class="language-toggle-label">EN</span></button>'
    + '<button id="theme-toggle" type="button"></button>'
    + '<div data-i18n="New chat">New chat</div>'
    + '<textarea data-i18n-placeholder="Ask the agent to explain a topic…"></textarea>'
    + '</body></html>',
    { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true }
  );
  const { window } = dom;
  for (const [key, value] of Object.entries(storage)) window.localStorage.setItem(key, value);
  window.eval(fs.readFileSync(path.join(FRONTEND_ROOT, 'scripts', 'i18n.js'), 'utf8'));
  return { dom, window, document: window.document };
}

test('i18n loads with the browser language and installs t() globally', () => {
  const { window } = createI18nDom();
  assert.equal(typeof window.t, 'function');
  assert.equal(window.uiLanguage, 'en');
  assert.equal(window.t('New chat'), 'New chat');
  assert.equal(window.t('Unknown key stays English'), 'Unknown key stays English');
});

test('switching to Persian translates keys, flips direction, and persists', () => {
  const { window, document } = createI18nDom();
  window.setUILanguage('fa');
  assert.equal(window.uiLanguage, 'fa');
  assert.equal(window.localStorage.getItem('lms-ui-language'), 'fa');
  assert.equal(document.documentElement.lang, 'fa');
  assert.equal(document.documentElement.dir, 'rtl');
  assert.equal(window.t('New chat'), 'گفت‌وگوی جدید');
  assert.equal(document.querySelector('[data-i18n="New chat"]').textContent, 'گفت‌وگوی جدید');
  assert.equal(document.querySelector('[data-i18n-placeholder]').getAttribute('placeholder'), 'از ایجنت بخواهید موضوعی را توضیح دهد…');
  window.setUILanguage('en');
  assert.equal(document.documentElement.dir, 'ltr');
  assert.equal(document.querySelector('[data-i18n="New chat"]').textContent, 'New chat');
});

test('language button switches between Persian and English', () => {
  const { window, document } = createI18nDom();
  const button = document.getElementById('language-toggle');
  button.click();
  assert.equal(document.documentElement.lang, 'fa');
  assert.equal(document.querySelector('[data-i18n="New chat"]').textContent, 'گفت‌وگوی جدید');
  button.click();
  assert.equal(document.documentElement.lang, 'en');
  assert.equal(window.localStorage.getItem('lms-ui-language'), 'en');
});

test('stored language and theme are restored on load', () => {
  const { window, document } = createI18nDom({ 'lms-ui-language': 'fa', 'lms-ui-theme': 'dark' });
  assert.equal(window.uiLanguage, 'fa');
  assert.equal(window.uiTheme, 'dark');
  assert.equal(document.documentElement.dir, 'rtl');
  assert.equal(document.documentElement.dataset.theme, 'dark');
});

test('placeholders interpolate and unknown keys fall back to English', () => {
  const { window } = createI18nDom({ 'lms-ui-language': 'fa' });
  assert.equal(window.t('Chapter {index} of {count} · {done}/{total} atoms complete', { index: 2, count: 9, done: 4, total: 30 }),
    'فصل 2 از 9 · 4/30 اتم کامل شد');
  assert.equal(window.t('Server message not in the dictionary'), 'Server message not in the dictionary');
});

test('every t() key used by the scripts exists in the Persian dictionary', () => {
  const i18nSource = fs.readFileSync(path.join(FRONTEND_ROOT, 'scripts', 'i18n.js'), 'utf8');
  const dictionarySource = i18nSource.slice(i18nSource.indexOf('PERSIAN_UI_STRINGS'), i18nSource.indexOf('function interpolateUITemplate'));
  const keys = new Set();
  for (const match of dictionarySource.matchAll(/"((?:[^"\\]|\\.)*)":\s*"/g)) {
    keys.add(JSON.parse(`"${match[1]}"`));
  }
  assert.ok(keys.size > 150, `dictionary should be substantial (got ${keys.size})`);
  const keyPattern = /\bt\((['"])((?:\\.|(?!\1).)*)\1/g;
  const scriptDir = path.join(FRONTEND_ROOT, 'scripts');
  const missing = [];
  for (const name of fs.readdirSync(scriptDir).filter(file => file.endsWith('.js') && file !== 'i18n.js')) {
    const source = fs.readFileSync(path.join(scriptDir, name), 'utf8');
    for (const match of source.matchAll(keyPattern)) {
      const key = match[2].replace(/\\'/g, "'");
      if (!keys.has(key)) missing.push(`${name}: ${key}`);
    }
  }
  assert.deepEqual(missing, []);
});

test('the static page translates every data-i18n key', () => {
  const dom = new JSDOM(
    fs.readFileSync(path.join(FRONTEND_ROOT, 'index.html'), 'utf8'),
    { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true }
  );
  const { window } = dom;
  window.eval(fs.readFileSync(path.join(FRONTEND_ROOT, 'scripts', 'i18n.js'), 'utf8'));
  window.setUILanguage('fa');
  const untranslated = [];
  for (const node of window.document.querySelectorAll('[data-i18n]')) {
    const key = node.getAttribute('data-i18n');
    if (node.textContent === key) untranslated.push(key);
  }
  assert.deepEqual(untranslated, []);
});

function persianDictionary() {
  const i18nSource = fs.readFileSync(path.join(FRONTEND_ROOT, 'scripts', 'i18n.js'), 'utf8');
  const dictionarySource = i18nSource.slice(i18nSource.indexOf('PERSIAN_UI_STRINGS'), i18nSource.indexOf('function interpolateUITemplate'));
  const keys = new Set();
  for (const match of dictionarySource.matchAll(/"((?:[^"\\]|\\.)*)":\s*"/g)) {
    keys.add(JSON.parse(`"${match[1]}"`));
  }
  return keys;
}

test('every shellT, libraryLabel, t, and data-i18n key exists in the Persian dictionary', () => {
  const keys = persianDictionary();
  const missing = [];
  const keyPattern = /\b(?:t|shellT|libraryLabel)\(\s*(['"])((?:\\.|(?!\1).)*)\1/g;
  const scriptDir = path.join(FRONTEND_ROOT, 'scripts');
  for (const name of fs.readdirSync(scriptDir).filter(file => file.endsWith('.js') && file !== 'i18n.js')) {
    const source = fs.readFileSync(path.join(scriptDir, name), 'utf8');
    for (const match of source.matchAll(keyPattern)) {
      const key = match[2].replace(/\\'/g, "'");
      if (!keys.has(key)) missing.push(`${name}: ${key}`);
    }
  }
  const html = fs.readFileSync(path.join(FRONTEND_ROOT, 'index.html'), 'utf8');
  for (const match of html.matchAll(/data-i18n(?:-[a-z-]+)?="([^"]+)"/g)) {
    if (!keys.has(match[1])) missing.push(`index.html: ${match[1]}`);
  }
  assert.deepEqual(missing, []);
});

test('dynamic UI keys (view subtitles, statuses, diagnostics) have Persian translations', () => {
  const keys = persianDictionary();
  const dynamicKeys = [
    'Home', 'Your learning workspace', 'My Learning', 'Focused course workspace',
    'AI Assistant', 'Ask questions about your documents', 'Create course', 'Turn a PDF into a structured course',
    'Library', 'Documents, reading paths, and generated resources', 'Knowledge Graphs', 'Explore topics and prerequisites',
    'not started', 'in progress', 'needs review', 'not needed', 'complete',
    'Brief', 'Standard', 'Deep',
    'No verified instructional source is available for this unit.',
    'The lesson cites a page that was not supplied in the source passages.',
    'The lesson does not explain the learning objective for: {atoms}',
    "The lesson's explanation is not supported by the supplied source passages for: {atoms}",
    'The semantic verification service is unavailable. Please retry.',
    'The semantic verifier returned an invalid response. Please retry.',
    'The lesson could not be parsed into a structured lesson. Rework this unit.',
    'Lesson progress', 'Complete',
  ];
  const missing = dynamicKeys.filter(key => !keys.has(key));
  assert.deepEqual(missing, []);
});

test('missing translations are detected instead of silently hidden', () => {
  const { window } = createI18nDom();
  window.setUILanguage('fa');
  const unknown = 'A brand new untranslated UI key';
  assert.equal(window.t(unknown), unknown);
  assert.ok(window.auditMissingUITranslations().includes(unknown));
  assert.equal(window.t('New chat'), 'گفت‌وگوی جدید');
  assert.ok(!window.auditMissingUITranslations().includes('New chat'));
});

test('dynamic error and notification templates are localized and interpolated', () => {
  const { window } = createI18nDom({ 'lms-ui-language': 'fa' });
  assert.equal(window.t('Course setup could not finish: {message}', { message: 'boom' }),
    'راه‌اندازی دوره کامل نشد: boom');
  assert.equal(window.t('Storage not ready: {message}', { message: 'x' }), 'ذخیره‌سازی آماده نیست: x');
  assert.equal(window.t('Could not get an answer: {message}', { message: 'y' }), 'پاسخی دریافت نشد: y');
  assert.equal(window.t('Imported {nodes} nodes and {edges} edges.', { nodes: 3, edges: 2 }), '3 گره و 2 یال درون‌ریزی شد.');
  assert.equal(window.t('Uploading PDF (120 of 480 bytes).'), 'بارگذاری PDF (120 از 480 بایت).');
  assert.equal(window.t('This file matches the previous upload. Resuming from Writing CSV.'),
    'این فایل با بارگذاری قبلی مطابقت دارد. ادامه از Writing CSV.');
  assert.equal(window.t('Python was not found (/usr/bin/python3). Set PYTHON to the Python executable path.'),
    'پایتون پیدا نشد (/usr/bin/python3). متغیر PYTHON را روی مسیر اجرایی پایتون تنظیم کنید.');
  assert.ok(!window.auditMissingUITranslations().includes('Uploading PDF (120 of 480 bytes).'));
});

test('English mode keeps UI keys in English', () => {
  const { window } = createI18nDom({ 'lms-ui-language': 'en' });
  assert.equal(window.t('New chat'), 'New chat');
  assert.equal(window.t('Focused course workspace'), 'Focused course workspace');
  assert.equal(window.t('Course setup could not finish: {message}', { message: 'boom' }),
    'Course setup could not finish: boom');
});

test('no hardcoded English UI string assignments remain in the scripts', () => {
  const scriptDir = path.join(FRONTEND_ROOT, 'scripts');
  const files = fs.readdirSync(scriptDir).filter(file => file.endsWith('.js') && file !== 'i18n.js');
  const assignment = /(?:\.(?:textContent|placeholder|title|ariaLabel)\s*=\s*|setAttribute\(\s*['"](?:aria-label|title|placeholder)['"]\s*,\s*)(['"])((?:\\.|(?!\1).)*)\1/g;
  const hits = [];
  for (const name of files) {
    const source = fs.readFileSync(path.join(scriptDir, name), 'utf8');
    for (const match of source.matchAll(assignment)) {
      const literal = match[2];
      if (!/[A-Za-z]{2,}/.test(literal)) continue;
      if (/^[A-Za-z0-9_.-]+$/.test(literal)) continue;
      hits.push(`${name}: ${literal}`);
    }
  }
  assert.deepEqual(hits, []);
});

test('switching the full empty-state page to Persian leaves no English UI text', () => {
  const dom = new JSDOM(
    fs.readFileSync(path.join(FRONTEND_ROOT, 'index.html'), 'utf8'),
    { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true }
  );
  const { window } = dom;
  window.fetch = () => Promise.resolve({ ok: true, json: async () => ({}) });
  const order = [
    'scripts/i18n.js', 'scripts/workspace-state.js', 'scripts/course-data.js',
    'vendor/marked.umd.js', 'vendor/katex/katex.min.js', 'vendor/purify.min.js',
    'scripts/course-rendering.js', 'scripts/app-events.js', 'scripts/assessments.js',
    'scripts/chat-and-uploads.js', 'scripts/app-shell.js',
  ];
  let bundle = '';
  for (const match of fs.readFileSync(path.join(FRONTEND_ROOT, 'index.html'), 'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g)) {
    bundle += `\n;${match[1]}\n`;
  }
  for (const script of order) bundle += `\n;${fs.readFileSync(path.join(FRONTEND_ROOT, script), 'utf8')}\n`;
  window.eval(bundle);
  window.setUILanguage('fa');

  const allowed = /^(I-LMS|PDF|AI|URL|API|EN|FA|LMS|IRT|BKT|FSRS|JSON|CSV|Neo4j|HTML|CSS|JS|HTTP|GET|POST|PUT|DELETE)$/i;
  const isEnglish = (value) => {
    const text = String(value || '').replace(/\s+/g, ' ').trim();
    if (!text) return false;
    if (/[\u0600-\u06FF]/.test(text)) return false;
    if (!/[A-Za-z]{2,}/.test(text)) return false;
    return !allowed.test(text);
  };
  const leftovers = [];
  const walker = window.document.createTreeWalker(window.document.body, window.NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (!parent || parent.closest('code,pre,script,style')) continue;
    if (isEnglish(node.textContent)) leftovers.push(node.textContent.trim());
  }
  for (const element of window.document.querySelectorAll('[aria-label],[title],[placeholder]')) {
    for (const attr of ['aria-label', 'title', 'placeholder']) {
      const value = element.getAttribute(attr);
      if (value && isEnglish(value)) leftovers.push(value);
    }
  }
  assert.deepEqual([...new Set(leftovers)], []);
  assert.deepEqual([...window.auditMissingUITranslations()], []);
  window.close();
});
