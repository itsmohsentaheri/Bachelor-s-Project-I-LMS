const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

class Element {
  constructor(tagName) {
    this.tagName = tagName;
    this.children = [];
    this.attributes = {};
    this.classList = { add() {} };
    this._text = '';
  }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
  get childNodes() { return this.children; }
  get firstChild() { return this.children[0]; }
  append(...children) { this.children.push(...children); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener() {}
}

const document = {
  createElement: name => new Element(name),
  createElementNS: (namespace, name) => new Element(name),
  createTextNode: text => ({ textContent: text }),
};
const context = vm.createContext({ document });
const renderer = fs.readFileSync(path.join(__dirname, '../scripts/course-rendering.js'), 'utf8');
vm.runInContext(renderer, context);

test('mixed Persian text uses RTL even when it begins with English', () => {
  const element = new Element('p');
  context.appendMarkdownInline(element, 'TCP چیست و چگونه کار می‌کند؟');
  assert.equal(element.dir, 'rtl');
  assert.equal(element.textContent, 'TCP چیست و چگونه کار می‌کند؟');
  const english = new Element('p');
  context.appendMarkdownInline(english, 'How does TCP work?');
  assert.equal(english.dir, 'ltr');
});

test('code and formula blocks keep left-to-right direction', () => {
  const element = new Element('div');
  context.appendMarkdown(element, 'برای `TCP/IP` مقدار را ببینید.\n\n```\nx = 1\n```');
  assert.equal(element.children[0].dir, 'rtl');
  assert.equal(element.children[0].children[1].dir, 'ltr');
  assert.equal(element.children[1].dir, 'ltr');
  assert.equal(element.children[1].textContent, 'x = 1');
});

test('inline dollar math renders left-to-right and code stays literal', () => {
  const element = new Element('p');
  context.appendMarkdownInline(element, '\u0646\u06cc\u0631\u0648 $F=ma$ \u0648 `$x$`');
  assert.equal(element.dir, 'rtl');
  const math = element.children.find(child => child.tagName === 'math');
  const code = element.children.find(child => child.tagName === 'code');
  assert.equal(math.attributes.dir, 'ltr');
  assert.equal(math.textContent, 'F=ma');
  assert.equal(code.textContent, '$x$');
});

test('Persian quiz options isolate their English answer markers', () => {
  const block = new Element('fieldset');
  context.renderAssessmentQuestion(block, {
    question: 'پروتکل TCP چیست؟',
    options: { A: 'انتقال داده', B: 'A test', C: 'گزینه سوم', D: 'گزینه چهارم' },
  }, 0, 'test', [], () => {});
  assert.equal(block.children[0].dir, 'rtl');
  const option = block.children[1];
  assert.equal(option.dir, 'rtl');
  assert.equal(option.children[1].tagName, 'bdi');
  assert.equal(option.children[1].dir, 'ltr');
  assert.equal(option.children[2].dir, 'rtl');
  assert.equal(block.children[2].dir, 'ltr');
});
