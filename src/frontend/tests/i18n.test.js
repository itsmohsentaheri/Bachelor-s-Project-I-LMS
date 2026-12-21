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
