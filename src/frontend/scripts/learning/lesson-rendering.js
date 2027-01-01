const PERSIAN_LETTER_CLASS = '\\u0621-\\u063A\\u0641-\\u064A\\u066E-\\u06D3\\u06FA-\\u06FF\\u0750-\\u077F\\u08A0-\\u08FF\\uFB50-\\uFDFF\\uFE70-\\uFEFF';
const PERSIAN_LETTER_GLOBAL = new RegExp(`[${PERSIAN_LETTER_CLASS}]`, 'gu');
const LATIN_LETTER_GLOBAL = /[A-Za-z]/g;
const PERSIAN_RUN_SOURCE = `[${PERSIAN_LETTER_CLASS}](?:[${PERSIAN_LETTER_CLASS}\\u200c]+)*`;
const TECHNICAL_CORE_SOURCE = '[A-Za-z0-9][A-Za-z0-9_./:+#%@~^=\\[\\]{}|&<>*,-]*[%°]?';
const TECHNICAL_ATOM_SOURCE = `(?:\\(${TECHNICAL_CORE_SOURCE}\\)|${TECHNICAL_CORE_SOURCE}\\(${TECHNICAL_CORE_SOURCE}\\)|${TECHNICAL_CORE_SOURCE})`;
const TECHNICAL_RUN_SOURCE = `${TECHNICAL_ATOM_SOURCE}(?: ${TECHNICAL_ATOM_SOURCE})*`;

function stripNonDirectionalMarkdown(text) {
  return String(text ?? '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`[^`]*`/g, ' ')
    .replace(/\$\$[\s\S]*?\$\$/g, ' ')
    .replace(/\\\[[\s\S]*?\\\]/g, ' ')
    .replace(/\\\([\s\S]*?\\\)/g, ' ')
    .replace(/\$[^$\n]*\$/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/[#>*_~`-]/g, ' ');
}

function detectTextLanguage(text) {
  const value = stripNonDirectionalMarkdown(text);
  const persian = (value.match(PERSIAN_LETTER_GLOBAL) || []).length;
  const latin = (value.match(LATIN_LETTER_GLOBAL) || []).length;
  if (!persian && !latin) return null;
  if (persian && persian >= latin) return 'fa';
  return latin ? 'en' : 'fa';
}

function detectDirection(text, fallback = 'ltr') {
  const language = detectTextLanguage(text);
  if (language === 'fa') return 'rtl';
  if (language === 'en') return 'ltr';
  return fallback;
}

function detectMixedDirection(text, contextDirection = 'ltr') {
  const value = stripNonDirectionalMarkdown(text);
  const persian = (value.match(PERSIAN_LETTER_GLOBAL) || []).length;
  const latin = (value.match(LATIN_LETTER_GLOBAL) || []).length;
  if (persian && latin) return contextDirection === 'rtl' ? 'rtl' : 'ltr';
  if (persian) return 'rtl';
  if (latin) return 'ltr';
  return contextDirection === 'rtl' ? 'rtl' : 'ltr';
}

function setTextDirection(element, text, fallback = 'auto') {
  const language = detectTextLanguage(text);
  element.dir = language === 'fa' ? 'rtl' : language === 'en' ? 'ltr' : fallback;
  element.classList.add('bidi-text');
  return element.dir;
}

function setDocumentLanguage(language) {
  const lang = language === 'fa' ? 'fa' : 'en';
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'fa' ? 'rtl' : 'ltr';
  }
  return lang;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function sanitizeUrl(value) {
  const url = String(value ?? '').trim();
  if (!url) return '';
  return /^(?:https?:|mailto:|tel:|\/|#|\.{1,2}\/)/i.test(url) ? url : '';
}

function normalizeFormulaSource(value) {
  let source = String(value ?? '').trim();
  const wrappers = [
    /^\$\$([\s\S]*)\$\$$/,
    /^\\\[([\s\S]*)\\\]$/,
    /^\\\(([\s\S]*)\\\)$/,
    /^\$([\s\S]*)\$$/,
  ];
  for (const wrapper of wrappers) {
    if (wrapper.test(source)) {
      source = source.replace(wrapper, '$1').trim();
      break;
    }
  }
  return source;
}

function compactFormulaText(value) {
  return String(value ?? '')
    .replace(/\\(?:left|right|displaystyle|textstyle)\b/g, '')
    .replace(/\s+/g, '');
}

function contentContainsFormula(content, formula) {
  const normalized = normalizeFormulaSource(formula);
  if (!normalized) return false;
  const contentText = String(content ?? '');
  const contentNormalized = contentText.replace(/\s+/g, ' ');
  const formulaNormalized = normalized.replace(/\s+/g, ' ');
  const escaped = escapeRegExp(formulaNormalized);
  const patterns = [
    new RegExp(`\\$\\$\\s*${escaped}\\s*\\$\\$`),
    new RegExp(`\\\\\\[\\s*${escaped}\\s*\\\\\\]`),
    new RegExp(`\\\\\\(\\s*${escaped}\\s*\\\\\\)`),
    new RegExp(`(?:^|\\n)\\s*(?:[-*+]\\s+)?\\$?\\s*${escaped}\\s*\\$?\\s*(?:$|\\n)`),
  ];
  if (patterns.some(pattern => pattern.test(contentNormalized))) return true;
  const contentCompact = compactFormulaText(contentText);
  const formulaCompact = compactFormulaText(normalized);
  if (formulaCompact.length < 6) return false;
  const compactPattern = new RegExp(`(?:\\$\\$|\\\\\\[|\\\\\\(|\\$)\\s*${escapeRegExp(formulaCompact)}\\s*(?:\\$\\$|\\\\\\]|\\\\\\)|\\$)`);
  return compactPattern.test(contentCompact);
}

function isExplicitCodeFormula(value) {
  const source = String(value ?? '').trim();
  return /^```[\s\S]*```$/.test(source) || /^`[^`]+`$/.test(source);
}

const blockMathExtension = {
  name: 'blockMath',
  level: 'block',
  start(src) {
    const match = /(?:^|\n)(\$\$|\\\[)/.exec(src);
    return match ? match.index + match[0].indexOf(match[1]) : undefined;
  },
  tokenizer(src) {
    let match = /^\$\$([\s\S]*?)\$\$[ \t]*(?:\n+|$)/.exec(src);
    if (match) return { type: 'blockMath', raw: match[0], text: match[1].trim() };
    match = /^\\\[([\s\S]*?)\\\][ \t]*(?:\n+|$)/.exec(src);
    if (match) return { type: 'blockMath', raw: match[0], text: match[1].trim() };
    return undefined;
  },
  renderer(token) {
    return renderBlockMathHtml(token.text);
  },
};

const inlineMathExtension = {
  name: 'inlineMath',
  level: 'inline',
  start(src) {
    return src.search(/\$|\\\(|\\\[/);
  },
  tokenizer(src) {
    let match = /^\\\(([\s\S]*?)\\\)/.exec(src);
    if (match) return { type: 'inlineMath', raw: match[0], text: match[1].trim(), display: false };
    match = /^\\\[([\s\S]*?)\\\]/.exec(src);
    if (match) return { type: 'inlineMath', raw: match[0], text: match[1].trim(), display: true };
    match = /^\$\$([\s\S]*?)\$\$/.exec(src);
    if (match) return { type: 'inlineMath', raw: match[0], text: match[1].trim(), display: true };
    match = /^\$(?!\s)((?:\\.|[^$\n])*?\S)\$(?!\d)/.exec(src);
    if (match) return { type: 'inlineMath', raw: match[0], text: match[1].trim(), display: false };
    return undefined;
  },
  renderer(token) {
    return renderInlineMathHtml(token.text, Boolean(token.display));
  },
};

let markdownEngine = null;

function getMarkedEngine() {
  if (markdownEngine) return markdownEngine;
  const markedLib = globalThis.marked;
  if (!markedLib) throw new Error('Markdown renderer is not loaded.');
  const engine = new markedLib.Marked({ gfm: true, breaks: false, pedantic: false });
  engine.use({
    renderer: {
      html(token) { return escapeHtml(token.text); },
      code(token) {
        const language = String(token.lang || '').trim().split(/\s+/)[0].replace(/[^A-Za-z0-9_+-]/g, '');
        const className = language ? ` class="language-${escapeHtml(language)}"` : '';
        return `<pre class="lesson-code" dir="ltr"><code${className} dir="ltr">${escapeHtml(token.text)}</code></pre>`;
      },
      codespan(token) {
        return `<code class="inline-code" dir="ltr">${escapeHtml(token.text)}</code>`;
      },
      link(token) {
        const href = sanitizeUrl(token.href);
        const text = this.parser.parseInline(token.tokens);
        if (!href) return text;
        const title = token.title ? ` title="${escapeHtml(token.title)}"` : '';
        return `<a href="${escapeHtml(href)}"${title} dir="auto">${text}</a>`;
      },
      image(token) {
        const src = sanitizeUrl(token.href);
        if (!src) return escapeHtml(token.text || '');
        const alt = escapeHtml(token.text || '');
        const title = token.title ? ` title="${escapeHtml(token.title)}"` : '';
        return `<img src="${escapeHtml(src)}" alt="${alt}"${title}>`;
      },
    },
    extensions: [blockMathExtension, inlineMathExtension],
  });
  markdownEngine = engine;
  return engine;
}

function renderMathHtml(expression, display, asSpan) {
  const source = String(expression ?? '').trim();
  const katexLib = globalThis.katex;
  if (!katexLib) {
    return `<span class="math-error" dir="ltr" role="note">${escapeHtml(window.t('[Math renderer unavailable]'))}</span>`;
  }
  try {
    const html = katexLib.renderToString(source, {
      displayMode: Boolean(display),
      throwOnError: true,
      strict: 'ignore',
      output: 'htmlAndMathml',
    });
    const tag = asSpan ? 'span' : 'div';
    const className = display ? 'math-expression math-display' : 'math-expression math-inline';
    return `<${tag} class="${className}" dir="ltr">${html}</${tag}>`;
  } catch (error) {
    return `<span class="math-error" dir="ltr" role="note" data-math-error="${escapeHtml(error.message || '')}">${escapeHtml(window.t('[Invalid math expression]'))}</span>`;
  }
}

function renderBlockMathHtml(expression) {
  return renderMathHtml(expression, true, false);
}

function renderInlineMathHtml(expression, display) {
  return renderMathHtml(expression, display, true);
}

function sanitizeRenderedHtml(html) {
  const withoutAnnotations = String(html).replace(/<annotation\b[^>]*>[\s\S]*?<\/annotation>/gi, '');
  const purifier = globalThis.DOMPurify;
  if (!purifier) return `<p dir="auto">${escapeHtml(withoutAnnotations)}</p>`;
  return purifier.sanitize(withoutAnnotations, {
    USE_PROFILES: { html: true, mathMl: true, svg: true },
    ADD_ATTR: ['dir', 'lang', 'role', 'aria-hidden', 'aria-label', 'data-math-error'],
    ALLOW_DATA_ATTR: true,
  });
}

function collectDirectionalText(node, skipNestedLists = false) {
  if (!node) return '';
  if (node.nodeType === 3) return node.nodeValue || '';
  if (node.nodeType !== 1) return '';
  const tag = node.tagName.toLowerCase();
  if (['code', 'pre', 'math', 'script', 'style', 'svg', 'bdi'].includes(tag)) return '';
  if (skipNestedLists && (tag === 'ul' || tag === 'ol')) return '';
  if (node.classList && (node.classList.contains('katex') || node.classList.contains('math-expression'))) return '';
  let text = '';
  for (const child of node.childNodes) text += collectDirectionalText(child, skipNestedLists);
  return text;
}

function applyBlockDirections(container, fallbackDirection) {
  const blockSelector = 'p, h1, h2, h3, h4, h5, h6, li, blockquote, td, th, ul, ol, table';
  for (const block of container.querySelectorAll(blockSelector)) {
    const text = collectDirectionalText(block, block.tagName.toLowerCase() === 'li');
    const tag = block.tagName.toLowerCase();
    const table = (tag === 'td' || tag === 'th') ? block.closest('table') : null;
    const direction = table
      ? detectMixedDirection(text, table.getAttribute('dir') || fallbackDirection)
      : detectDirection(text, fallbackDirection);
    if (direction === 'rtl' || direction === 'ltr') {
      block.setAttribute('dir', direction);
      block.setAttribute('lang', direction === 'rtl' ? 'fa' : 'en');
    }
  }
  for (const math of container.querySelectorAll('math')) math.setAttribute('dir', 'ltr');
  for (const link of container.querySelectorAll('a')) {
    if (!link.hasAttribute('dir')) link.setAttribute('dir', 'auto');
  }
  for (const table of container.querySelectorAll('table')) {
    if (table.parentElement && table.parentElement.classList.contains('table-scroll')) continue;
    const wrapper = document.createElement('div');
    wrapper.className = 'table-scroll';
    wrapper.dir = table.getAttribute('dir') || fallbackDirection || 'auto';
    table.replaceWith(wrapper);
    wrapper.append(table);
  }
}

function splitBidiSegments(text, blockDirection) {
  const pattern = new RegExp(blockDirection === 'rtl' ? TECHNICAL_RUN_SOURCE : PERSIAN_RUN_SOURCE, 'g');
  const segments = [];
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > cursor) segments.push({ text: text.slice(cursor, match.index), isolate: false });
    segments.push({
      text: match[0],
      isolate: true,
      dir: blockDirection === 'rtl' ? 'ltr' : 'rtl',
    });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) segments.push({ text: text.slice(cursor), isolate: false });
  return segments;
}

function wrapBidiTextNodes(root, fallbackDirection) {
  if (typeof document.createTreeWalker !== 'function') return;
  const walker = document.createTreeWalker(root, 4, {
    acceptNode(node) {
      const parent = node.parentElement;
      if (!parent) return 2;
      const tag = parent.tagName.toLowerCase();
      if (['code', 'pre', 'math', 'script', 'style', 'svg', 'bdi'].includes(tag)) return 2;
      if (parent.closest('.katex, .math-expression, .math-display, .math-inline')) return 2;
      if (!node.nodeValue || !node.nodeValue.trim()) return 2;
      return 1;
    },
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const directionHost = node.parentElement?.closest('[dir]');
    const blockDirection = directionHost?.getAttribute('dir') || fallbackDirection;
    if (blockDirection !== 'rtl' && blockDirection !== 'ltr') continue;
    const segments = splitBidiSegments(node.nodeValue, blockDirection);
    if (!segments.some(segment => segment.isolate)) continue;
    const fragment = document.createDocumentFragment();
    for (const segment of segments) {
      if (segment.isolate) {
        const bdi = document.createElement('bdi');
        bdi.dir = segment.dir;
        bdi.textContent = segment.text;
        fragment.append(bdi);
      } else {
        fragment.append(document.createTextNode(segment.text));
      }
    }
    node.replaceWith(fragment);
  }
}

function appendMarkdown(parent, markdown) {
  const source = String(markdown ?? '');
  if (!source.trim()) return;
  const engine = getMarkedEngine();
  const sanitized = sanitizeRenderedHtml(engine.parse(source));
  const container = document.createElement('div');
  container.innerHTML = sanitized;
  const fallbackDirection = detectDirection(source, 'ltr');
  applyBlockDirections(container, fallbackDirection);
  wrapBidiTextNodes(container, fallbackDirection);
  parent.append(...Array.from(container.childNodes));
}

function appendMarkdownInline(parent, text) {
  const source = String(text ?? '');
  setTextDirection(parent, source);
  if (!source.trim()) return;
  const engine = getMarkedEngine();
  const sanitized = sanitizeRenderedHtml(engine.parseInline(source));
  const container = document.createElement('div');
  container.innerHTML = sanitized;
  const fallbackDirection = parent.dir === 'rtl' ? 'rtl' : parent.dir === 'ltr' ? 'ltr' : detectDirection(source, 'ltr');
  applyBlockDirections(container, fallbackDirection);
  wrapBidiTextNodes(container, fallbackDirection);
  parent.append(...Array.from(container.childNodes));
}

function depthLabel(depth) {
  return window.t(depth === 'brief' ? 'Brief' : depth === 'deep' ? 'Deep' : 'Standard');
}

function appendLines(parent, title, lines) {
  const items = Array.isArray(lines)
    ? lines
    : typeof lines === 'string'
      ? lines.split(/\r?\n/).filter(line => line.trim())
      : [];
  if (!items.length) return;
  const heading = document.createElement('h4');
  heading.textContent = window.t(title);
  setTextDirection(heading, heading.textContent);
  parent.append(heading);
  const list = document.createElement('ul');
  setTextDirection(list, items.join(' '));
  for (const line of items) {
    const item = document.createElement('li');
    setTextDirection(item, line);
    appendMarkdown(item, line);
    list.append(item);
  }
  parent.append(list);
}

function lessonMarkdown(content, title) {
  const text = String(content || '').trim();
  if (!text) return '';
  if (/^(?:#{1,6}\s|\s*[-*+]\s+|\s*\d+\.\s+|>\s?|```|\$\$|\\\[|\|.*\|)/m.test(text)) return text;
  return `# ${title || 'Lesson'}\n\n## Explanation\n\n${text}`;
}

function collectLessonText(lesson) {
  if (!lesson) return '';
  if (typeof lesson === 'string') return lesson;
  const parts = [lesson.title, lesson.introduction, lesson.markdown, lesson.content, lesson.explanation, lesson.summary];
  for (const key of ['worked_examples', 'common_mistakes', 'key_takeaways']) {
    const value = lesson[key];
    if (Array.isArray(value)) parts.push(...value);
    else if (typeof value === 'string') parts.push(value);
  }
  for (const section of lesson.sections || []) {
    parts.push(section.title, section.content);
    const examples = section.examples;
    if (Array.isArray(examples)) parts.push(...examples);
    else if (typeof examples === 'string') parts.push(examples);
  }
  return parts.filter(Boolean).join('\n');
}

function detectLessonLanguage(lesson) {
  if (lesson && typeof lesson === 'object' && ['fa', 'en'].includes(lesson.teaching_language)) {
    return lesson.teaching_language;
  }
  return detectTextLanguage(collectLessonText(lesson)) || 'en';
}

function appendFormulaCode(parent, formula) {
  let code = String(formula ?? '').trim();
  const fence = /^```[^\n]*\n?([\s\S]*?)```$/.exec(code);
  if (fence) code = fence[1];
  else code = code.replace(/^`([\s\S]*)`$/, '$1');
  const pre = document.createElement('pre');
  pre.className = 'lesson-formula-code';
  pre.dir = 'ltr';
  const body = document.createElement('code');
  body.dir = 'ltr';
  body.textContent = code.replace(/\n$/, '');
  pre.append(body);
  parent.append(pre);
}

function appendDisplayMath(parent, expression, extraClass = '') {
  const source = normalizeFormulaSource(expression);
  const container = document.createElement('div');
  container.className = `math-expression math-display${extraClass ? ` ${extraClass}` : ''}`;
  container.dir = 'ltr';
  container.lang = 'en';
  const katexLib = globalThis.katex;
  if (!katexLib) {
    container.classList.add('math-error');
    container.textContent = window.t('[Math renderer unavailable]');
    container.dataset.mathSource = source;
    parent.append(container);
    return;
  }
  try {
    katexLib.render(source, container, {
      displayMode: true,
      throwOnError: true,
      strict: 'ignore',
      output: 'htmlAndMathml',
    });
    for (const annotation of container.querySelectorAll('annotation')) annotation.remove();
    for (const math of container.querySelectorAll('math')) math.setAttribute('dir', 'ltr');
  } catch (error) {
    container.classList.add('math-error');
    container.textContent = window.t('[Invalid math expression]');
    container.dataset.mathSource = source;
    container.title = error.message || window.t('Invalid math expression');
  }
  parent.append(container);
}

function appendSectionFormulas(parent, section) {
  const raw = section?.formulas;
  const formulas = Array.isArray(raw)
    ? raw
    : typeof raw === 'string'
      ? (raw.includes('\\begin') || raw.includes('$$') || raw.includes('\\[') ? [raw] : raw.split(/\r?\n/))
      : [];
  if (!formulas.length) return;
  const content = String(section?.content || '');
  const container = document.createElement('div');
  container.className = 'lesson-formulas';
  const seen = new Set();
  for (const rawFormula of formulas) {
    const formula = String(rawFormula ?? '').trim();
    if (!formula) continue;
    if (contentContainsFormula(content, formula)) continue;
    const normalized = normalizeFormulaSource(formula);
    if (!normalized || seen.has(normalized)) continue;
    seen.add(normalized);
    if (isExplicitCodeFormula(formula)) {
      appendFormulaCode(container, formula);
    } else {
      appendDisplayMath(container, formula, 'lesson-formula');
    }
  }
  if (container.childNodes.length) parent.append(container);
}

function renderLesson(card, lesson) {
  if (!lesson) return;
  const language = detectLessonLanguage(lesson);
  setDocumentLanguage(language);
  const box = document.createElement('div');
  box.className = 'course-lesson lesson-structured';
  box.lang = language;
  box.dir = language === 'fa' ? 'rtl' : 'ltr';
  if (typeof lesson === 'string') {
    appendMarkdown(box, lessonMarkdown(lesson, 'Lesson')); card.append(box); return;
  }
  const diagnosticKeys = {
    source_unavailable: 'No verified instructional source is available for this unit.',
    citation_invalid: 'The lesson cites a page that was not supplied in the source passages.',
    objective_not_explained: 'The lesson does not explain the learning objective for: {atoms}',
    semantic_ungrounded: "The lesson's explanation is not supported by the supplied source passages for: {atoms}",
    verifier_unavailable: 'The semantic verification service is unavailable. Please retry.',
    verifier_invalid_response: 'The semantic verifier returned an invalid response. Please retry.',
    lesson_parse_failed: 'The lesson could not be parsed into a structured lesson. Rework this unit.',
  };
  const diagnostics = Array.isArray(lesson.diagnostics) ? lesson.diagnostics : [];
  if (diagnostics.length) {
    const messages = diagnostics.map(diagnostic => {
      const key = diagnosticKeys[diagnostic?.code];
      return key ? window.t(key, { atoms: (diagnostic.atoms || []).join(', ') }) : String(diagnostic?.message || '');
    }).filter(Boolean);
    if (messages.length) {
      const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.dir = 'auto'; warn.textContent = messages.join(' '); box.append(warn);
    }
  } else if (Array.isArray(lesson.warnings) && lesson.warnings.length) {
    const warnings = lesson.warnings.map(warning => {
      const match = String(warning).match(/^Teaching coverage is unverified for: (.*)$/s);
      return match ? window.t('Teaching coverage is unverified for: {atoms}', { atoms: match[1] }) : String(warning);
    });
    const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.dir = 'auto'; warn.textContent = warnings.join(' '); box.append(warn);
  }
  if (lesson.format === 'plain' || lesson.format === 'markdown') {
    const content = lesson.markdown || lesson.content || lesson.sections?.[0]?.content || '';
    appendMarkdown(box, lessonMarkdown(content, lesson.title)); card.append(box); return;
  }
  if (lesson.introduction) appendMarkdown(box, lesson.introduction);
  const sections = Array.isArray(lesson.sections) ? lesson.sections : [];
  for (const section of sections) {
    const sec = document.createElement('section'); sec.className = 'lesson-section';
    const title = document.createElement('h4'); appendMarkdownInline(title, section.title || window.t('Section')); sec.append(title);
    if (Array.isArray(section.atom_ids) && section.atom_ids.length) {
      const meta = document.createElement('div'); meta.className = 'lesson-atoms'; meta.dir = 'auto'; meta.lang = window.uiLanguage; meta.textContent = window.t('Teaches: {atoms}', { atoms: section.atom_ids.join(', ') }); sec.append(meta);
    }
    appendMarkdown(sec, section.content || '');
    appendSectionFormulas(sec, section);
    appendLines(sec, 'Examples', section.examples);
    if (Array.isArray(section.source_refs) && section.source_refs.length) {
      const src = document.createElement('div'); src.className = 'lesson-sources'; src.dir = 'auto'; src.lang = window.uiLanguage; src.textContent = window.t('Sources: {refs}', { refs: section.source_refs.join(', ') }); sec.append(src);
    }
    box.append(sec);
  }
  if (!sections.length) {
    const fallbackContent = lesson.content || lesson.markdown || lesson.explanation || '';
    if (fallbackContent) appendMarkdown(box, fallbackContent);
  }
  appendLines(box, 'Worked examples', lesson.worked_examples);
  appendLines(box, 'Common mistakes', lesson.common_mistakes);
  appendLines(box, 'Summary', lesson.summary);
  appendLines(box, 'Key takeaways', lesson.key_takeaways);
  if (Array.isArray(lesson.sources) && lesson.sources.length) {
    const src = document.createElement('div'); src.className = 'lesson-sources'; src.dir = 'auto'; src.lang = window.uiLanguage;
    src.textContent = window.t('Sources: {refs}', { refs: lesson.sources.map(item => item.ref || window.t('Page {page}', { page: item.page })).join(', ') });
    box.append(src);
  }
  card.append(box);
}

function renderExpansion(card, expansion) {
  const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
  const headingText = window.t('Extra explanation');
  const heading = document.createElement('h4'); setTextDirection(heading, headingText); heading.textContent = headingText; box.append(heading);
  if (expansion.introduction) appendMarkdown(box, expansion.introduction);
  appendLines(box, 'Key points', expansion.key_points);
  if (expansion.example) appendMarkdown(box, window.t('Example: {example}', { example: expansion.example }));
  if (expansion.practice) appendMarkdown(box, window.t('Practice: {practice}', { practice: expansion.practice }));
  if (expansion.answer) appendMarkdown(box, window.t('Answer: {answer}', { answer: expansion.answer }));
  if (expansion.content) appendMarkdown(box, expansion.content);
  card.append(box);
}

function renderAssessmentQuestion(block, q, index, name, answers, onAnswer) {
  const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
  if (q.type === 'explanatory') {
    const response = document.createElement('textarea'); response.rows = 4; response.maxLength = 5000;
    response.className = 'quiz-response'; response.dir = 'auto'; response.placeholder = window.t('Write your explanation…');
    response.setAttribute('aria-label', window.t('Answer to question {index}', { index: index + 1 })); response.value = answers[index] || '';
    response.addEventListener('input', () => {
      answers[index] = response.value;
      const submit = block.closest('.atom-test')?.querySelector('button[type="button"]') || block.assessmentSubmit;
      if (submit) submit.disabled = courseBusy || answers.filter(answer => String(answer || '').trim()).length !== answers.length;
    }); block.append(response); return;
  }
  for (const letter of 'ABCD') {
    const label = document.createElement('label'); label.className = 'quiz-option'; setTextDirection(label, q.options[letter]);
    const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `${name}-${index}`; radio.value = letter; radio.checked = answers[index] === letter;
    radio.addEventListener('change', () => { answers[index] = letter; onAnswer?.(); });
    const marker = document.createElement('bdi'); marker.className = 'quiz-option-marker'; marker.dir = 'ltr'; marker.textContent = `${letter}.`;
    const text = document.createElement('span'); appendMarkdownInline(text, q.options[letter]); label.append(radio, marker, text); block.append(label);
  }
}

function chapterQuizResultIndex(chat, chapter) {
  const unitIds = new Set((chapter.units || []).map(unit => unit.unit_id));
  const nodeIds = new Set([...(chapter.atom_ids || []), ...(chapter.units || []).flatMap(unit => unit.atom_ids || [])]);
  const messages = chat?.messages || [];
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index];
    if (['unit_test_result', 'interactive_unit_result'].includes(message.kind) && message.passed &&
        (unitIds.has(message.unit_id) || nodeIds.has(message.node_id))) return index;
  }
  return -1;
}

function appendChapterQuiz(card, chapter) {
  if (chapter.quiz) {
    const quiz = document.createElement('div'); quiz.className = 'atom-test';
    const quizHeading = document.createElement('h3');
    quizHeading.textContent = window.t('Chapter {index} quiz · {count} questions', { index: chapter.index + 1, count: chapter.quiz.questions.length });
    quiz.append(quizHeading);
    chapter.quiz.questions.forEach((q, index) => {
      const block = document.createElement('fieldset'); block.classList.add('course-chat-followup');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = window.t(q.origin === 'book' ? 'From the book' : 'Generated from the book text'); block.append(origin); }
      renderAssessmentQuestion(block, q, index, 'chapter', chapterAnswers, renderCourse);
      quiz.append(block);
    });
    const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
    submit.disabled = courseBusy || chapterAnswers.filter(answer => String(answer || '').trim()).length !== chapter.quiz.questions.length;
    submit.classList.add('course-chat-followup');
    quiz.append(submit); card.append(quiz);
  } else if (chapter.complete && !chapter.quiz_complete && chapter.quiz_required !== false) {
    const quiz = document.createElement('div'); quiz.className = 'course-final course-chat-followup';
    quiz.textContent = window.t('Chapter {index} complete. Pass the chapter quiz to unlock the next chapter.', { index: chapter.index + 1 });
    if (window.lmsShell?.getView?.() === 'course' || chapterQuizResultIndex(activeChat(), chapter) < 0) quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
    card.append(quiz);
  }
  if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
  if (chapterResult?.review) {
    const score = document.createElement('h3'); score.textContent = window.t('Chapter quiz score: {score}%', { score: chapterResult.score }); card.append(score);
    chapterResult.review.forEach((item, index) => { const row = document.createElement('div'); row.className = 'quiz-review-row'; appendMarkdown(row, item.type === 'explanatory' ? `${index + 1}. ${window.t('Your answer: {selected} · Expected idea: {answer}', { selected: item.selected, answer: item.answer })}. ${item.explanation}` : `${index + 1}. ${window.t('Your answer: {selected} · Correct: {answer}', { selected: item.selected, answer: item.answer })}. ${item.explanation}`); card.append(row); });
    if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = window.t('Score at least 80% to unlock the next chapter.'); card.append(hint); }
  }
  if (chapter.quiz_complete && (window.lmsShell?.getView?.() === 'course' || !(activeChat()?.messages || []).some(message => message.kind === 'chapter_test_result' && message.chapter_title === chapter.title))) {
    const nextChapter = roadmap.chapters[chapter.index + 1];
    if (nextChapter) card.append(courseButton(window.t('Start chapter {index}: {title}', { index: nextChapter.index + 1, title: nextChapter.title }), () => {
      selectedAtomId = nextChapter.atom_ids[0]; selectedUnitId = null; atomResult = null; chapterResult = null; chapterAnswers = [];
      renderRoadmap(); renderCourse();
    }, true));
  }
}

function ensureChapterPlan(chapter) {
  const chat = activeChat();
  if (!chat?.documentId || courseBusy || !roadmap?.adaptive?.enabled) return;
  const key = `${chat.id}:${chat.documentId}:${chapter.title}`;
  if (planBootstraps.has(key) || planBootstrapErrors.has(key)) return;
  planBootstraps.add(key);
  roadmapRequest('teaching_plan', { chapter: chapter.title })
    .then(result => {
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
      rememberRoadmap(chat, result); renderRoadmap(); renderCourse();
    })
    .catch(error => {
      planBootstraps.delete(key);
      planBootstrapErrors.set(key, error.message);
      if (activeChat()?.id === chat.id && activeChat()?.documentId === chat.documentId) renderCourse();
      errorNotification(error.message);
    });
}

function renderSocraticTest(card, atom) {
  const test = atom.test;
  const form = document.createElement('section'); form.className = 'atom-test socratic-test';
  const heading = document.createElement('h3');
  heading.textContent = window.t('Socratic learning · Question {index} of {count}', { index: test.question_index + 1, count: test.question_count });
  form.append(heading);
  const intro = document.createElement('p'); intro.className = 'socratic-instructions';
  intro.textContent = window.t('Explain your thinking. Your tutor will ask a follow-up, then score your understanding.');
  form.append(intro);
  (test.dialogue || []).forEach((item, index) => {
    const block = document.createElement('div'); block.className = 'socratic-dialogue';
    block.append(
      socraticMessage(window.t('Tutor · Question {index}', { index: index + 1 }), item.question, 'tutor'),
      socraticMessage(window.t('You'), item.answer, 'learner'),
      socraticMessage(window.t('Tutor · Follow-up'), item.probe, 'tutor'),
      socraticMessage(window.t('You · Reflection'), item.reflection, 'learner'),
    );
    form.append(block);
  });
  if (test.phase === 'probe') {
    form.append(socraticMessage(window.t('You · Your previous answer'), test.current_answer, 'learner'));
    form.append(socraticMessage(window.t('Tutor · Feedback'), test.feedback || window.t('Thanks for sharing your reasoning.'), 'tutor'));
    form.append(socraticMessage(window.t('Tutor · Follow-up question'), test.probe || window.t('What evidence supports your answer?'), 'tutor follow-up'));
  } else {
    form.append(socraticMessage(window.t('Tutor · Question'), test.question || window.t('Explain this idea in your own words.'), 'tutor prompt'));
  }
  for (const message of form.querySelectorAll('.socratic-message')) message.classList.add('course-chat-followup');
  const response = document.createElement('div'); response.className = 'course-chat-followup';
  const input = document.createElement('textarea');
  input.rows = 4; input.maxLength = 3000; input.dir = 'auto'; input.placeholder = window.t('Write your answer…');
  input.setAttribute('aria-label', window.t('Your Socratic answer')); response.append(input);
  const switchControls = document.createElement('div'); switchControls.className = 'socratic-switch-controls';
  switchControls.append(courseButton('Switch to standard test', () => courseAction('atom_test', { replace: true })));
  appendCourseActionError(switchControls, ['atom_test']); response.append(switchControls);
  const submit = courseButton(test.phase === 'probe' && test.question_index + 1 === test.question_count ? 'Finish Socratic assessment' : 'Continue',
    () => courseAction('socratic_reply', { test_id: test.id, answer: input.value }), true);
  submit.disabled = courseBusy; response.append(submit);
  appendCourseActionError(response, ['socratic_reply']); form.append(response);
  card.append(form);
}

function renderRelatedResources(container, atoms) {
  const available = atoms.filter(atom => Array.isArray(atom.related_resources) && atom.related_resources.length);
  if (!available.length) return;
  const section = document.createElement('section');
  const note = document.createElement('p');
  note.textContent = window.t('Consult these additional resources for a better understanding of this topic:');
  section.append(note);
  for (const atom of available) {
    const title = document.createElement('h4'); title.textContent = atom.title; section.append(title);
    const list = document.createElement('ul');
    for (const resource of atom.related_resources) {
      if (!/^https?:\/\//i.test(resource.url || '')) continue;
      const item = document.createElement('li');
      const link = document.createElement('a'); link.href = resource.url; link.textContent = resource.title;
      link.target = '_blank'; link.rel = 'noopener noreferrer'; item.append(link); list.append(item);
    }
    section.append(list);
  }
  container.append(section);
}

function createLessonControls(unit, atom, chapter, interactive, runAction = (...args) => courseAction(...args)) {
  const controls = document.createElement('div'); controls.className = 'course-controls';
  if (unit.lesson && !interactive) {
    controls.append(courseButton('Start interactive lesson', () => runAction('interactive_start', { unit_id: unit.unit_id, language: window.uiLanguage || 'en' }), true));
    controls.append(courseButton('Rework · explain again', () => runAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title, force: true })));
    if (!atom.test) {
      controls.append(courseButton('Practice questions', () => runAction('atom_test')));
      if (atom.socratic_eligible) controls.append(courseButton('Socratic test', () => runAction('socratic_test')));
    }
  }
  const weak = (atom.score != null && atom.score < 80) || atom.status === 'needs_review';
  if (unit.lesson && weak) controls.append(courseButton('Explain this concept more', () => runAction('expand_atom', { node_id: atom.node_id, reason: 'review' })));
  return controls;
}

function createUnitAssessmentOverview(unit, runAction = (...args) => courseAction(...args)) {
  const overview = document.createElement('div'); overview.className = 'atom-test';
  const heading = document.createElement('h3'); heading.textContent = window.t('Unit test'); overview.append(heading);
  const hint = document.createElement('p'); hint.textContent = window.t('Score at least 70% to complete this unit and unlock the next one.'); overview.append(hint);
  if (unit.assessment_score != null) {
    const score = document.createElement('p'); score.textContent = window.t('Last unit test score: {score}%', { score: unit.assessment_score }); overview.append(score);
  }
  if (!unit.assessment && unit.status !== 'complete') overview.append(courseButton('Start unit test', () => runAction('unit_test', { unit_id: unit.unit_id }), true));
  return overview;
}

function renderSavedCourseLesson(container, message) {
  container.className = 'course-lesson-followup';
  if (message.lesson_mode === 'interactive' && Number.isInteger(message.section_index) && Number.isInteger(message.section_count)) {
    const progress = document.createElement('p');
    progress.textContent = `${window.t('Lesson progress')}: ${Math.min(message.section_index + 1, message.section_count)}/${message.section_count}`;
    setTextDirection(progress, progress.textContent);
    container.append(progress);
  }
  renderLesson(container, message.lesson);
  renderRelatedResources(container, message.atoms || []);
  if (message.lesson_scope !== 'unit') return;
  const chapter = (roadmap?.chapters || []).find(item => item.units?.some(unit => unit.unit_id === message.unit_id))
    || { title: message.chapter_title };
  const currentUnit = chapter.units?.find(unit => unit.unit_id === message.unit_id);
  const unit = { ...message.unit_state, ...currentUnit, unit_id: message.unit_id, lesson: message.lesson };
  const nodeId = message.node_id || currentUnit?.atom_ids?.[0] || message.atoms?.[0]?.node_id;
  const atom = roadmap?.atoms?.find(item => item.node_id === nodeId) || message.atoms?.find(item => item.node_id === nodeId) || { node_id: nodeId };
  const interactive = message.lesson_mode === 'interactive' ? { status: 'active' } : null;
  const runAction = (action, extra) => {
    if (!nodeId || !roadmap?.atoms?.some(item => item.node_id === nodeId)) return;
    if (selectedAtomId !== nodeId) selectAtom(nodeId);
    window.lmsShell?.setView?.('course');
    courseAction(action, extra);
  };
  const controls = createLessonControls(unit, atom, chapter, interactive, runAction);
  if (controls.childNodes.length) container.append(controls);
  if (message.lesson_mode === 'standard' && !currentUnit?.interactive) {
    container.append(createUnitAssessmentOverview(unit, runAction));
  }
  if (!roadmap?.atoms?.some(item => item.node_id === nodeId)) {
    for (const button of container.querySelectorAll('.course-controls button, .atom-test button')) button.disabled = true;
  }
}

function appendAtomHelp(container, atom) {
  if (!atom?.node_id) return;
  const button = courseButton('Ask for help', () => openAtomHelp(atom.node_id));
  button.classList.add('atom-help-button');
  button.dataset.nodeId = atom.node_id;
  button.setAttribute('aria-controls', 'course-chat-slot');
  button.setAttribute('aria-expanded', String(window.courseHelpContext?.nodeId === atom.node_id));
  button.setAttribute('aria-label', window.t('Ask for help') + ': ' + (atom.title || atom.node_id));
  container.append(button);
}

function appendLessonHelp(container, lesson, fallbackAtom) {
  const sections = container.querySelectorAll('.lesson-section');
  let added = false;
  (lesson.sections || []).forEach((section, index) => {
    const ids = section.atom_ids || [];
    const atom = roadmap?.atoms?.find(item => item.node_id === ids[ids.length - 1]);
    if (atom && sections[index]) { appendAtomHelp(sections[index], atom); added = true; }
  });
  if (!added) appendAtomHelp(container, fallbackAtom);
}

window.courseHelpContext = null;

function closeAtomHelp() {
  const slot = document.getElementById('course-chat-slot');
  if (!slot || slot.hidden) return;
  const trigger = document.querySelector('.atom-help-button[aria-expanded="true"]');
  window.courseHelpContext = null;
  slot.hidden = true;
  trigger?.setAttribute('aria-expanded', 'false');
  trigger?.focus({ preventScroll: true });
  trigger?.scrollIntoView?.({ block: 'nearest' });
}

function openAtomHelp(nodeId) {
  const chat = activeChat();
  const atom = roadmap?.atoms?.find(item => item.node_id === nodeId);
  if (!chat || !atom) return;
  window.courseHelpContext = { chatId: chat.id, documentId: chat.documentId, nodeId };
  const context = document.getElementById('course-chat-context');
  if (context) context.textContent = atom.title;
  const slot = document.getElementById('course-chat-slot');
  if (slot) slot.hidden = false;
  for (const trigger of document.querySelectorAll('.atom-help-button')) {
    trigger.setAttribute('aria-expanded', String(trigger.dataset.nodeId === nodeId));
  }
  document.querySelector('.atom-help-button[aria-expanded="true"]')?.scrollIntoView?.({ block: 'nearest' });
  const messages = document.getElementById('agent-messages');
  if (messages) messages.scrollTop = messages.scrollHeight;
  syncLessonConversation();
  document.getElementById('agent-input')?.focus();
}

function renderUnitCourse(atom, chapter, unit) {
  const card = document.createElement('div'); card.className = 'course-card';
  const index = chapter.units.findIndex(item => item.unit_id === unit.unit_id);
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = window.t('Chapter {chapter} · Unit {unit} of {count} · {status}', {
    chapter: chapter.index + 1, unit: index + 1, count: chapter.units.length,
    status: window.t(unit.status.replaceAll('_', ' ')),
  });
  card.append(heading);
  const title = document.createElement('h3'); title.textContent = unit.title; card.append(title);
  {
    const introduction = document.createElement('p');
    introduction.textContent = window.t('Next unit: {title}', { title: unit.title }); card.append(introduction);
    const objectives = (unit.learning_objectives || []).filter(Boolean);
    if (!objectives.length && atom.objective) objectives.push(atom.objective);
    for (const objective of objectives) {
      const description = document.createElement('p');
      description.textContent = window.t('Learning objective: {objective}', { objective: displayLearningObjective(objective) });
      setTextDirection(description, description.textContent); card.append(description);
    }
    const choice = document.createElement('p');
    choice.textContent = window.t('Choose how you would like to learn this unit.'); card.append(choice);
  }
  const meta = document.createElement('div'); meta.className = 'unit-meta';
  const depth = document.createElement('span'); depth.className = `depth-badge ${unit.teaching_depth}`; depth.textContent = depthLabel(unit.teaching_depth);
  const minutes = document.createElement('span'); minutes.textContent = window.t('{minutes} min', { minutes: unit.estimated_minutes });
  const concepts = document.createElement('span'); concepts.textContent = window.t(unit.atom_ids.length === 1 ? '{count} concept' : '{count} concepts', { count: unit.atom_ids.length });
  meta.append(depth, minutes, concepts);
  if (unit.optional_enrichment) { const optional = document.createElement('span'); optional.textContent = window.t('Optional enrichment'); meta.append(optional); }
  card.append(meta);
  if (chapter.plan?.stale) { const warn = document.createElement('p'); warn.className = 'lesson-warning'; warn.textContent = window.t('This teaching plan may be out of date; your progress is preserved.'); card.append(warn); }
  const progress = roadmap.progress || {};
  const dual = document.createElement('p'); dual.className = 'progress-dual';
  dual.textContent = window.t('Teaching units: {units}/{total} completed · Learning atoms: {atoms}/{atomTotal} mastered', {
    units: progress.units_complete ?? 0, total: progress.units_total ?? chapter.units.length,
    atoms: progress.atoms_complete ?? 0, atomTotal: progress.atoms_total ?? roadmap.atoms.length,
  });
  card.append(dual);
  const list = document.createElement('div'); list.className = 'concept-list';
  const listTitle = document.createElement('h4'); listTitle.textContent = window.t('Concepts in this unit'); list.append(listTitle);
  const chips = document.createElement('div'); chips.className = 'atom-chips';
  for (const atomId of unit.atom_ids) {
    const item = roadmap.atoms.find(candidate => candidate.node_id === atomId);
    if (!item) continue;
    const chip = document.createElement('button'); chip.type = 'button';
    chip.className = `atom-chip${item.node_id === selectedAtomId ? ' selected' : ''}${item.status === 'complete' ? ' complete' : ''}`;
    const score = item.score != null ? ` · ${item.score}%` : '';
    chip.textContent = `${item.title} · ${window.t(item.status.replaceAll('_', ' '))}${score}`;
    chip.disabled = courseBusy || item.locked;
    chip.addEventListener('click', () => {
      selectedAtomId = item.node_id; selectedUnitId = unit.unit_id;
      atomAnswers = []; atomResult = null; renderRoadmap(); renderCourse();
    });
    chips.append(chip);
  }
  list.append(chips); card.append(list);
  const interactive = unit.interactive;
  let lessonContent = null;
  if (interactive) {
    const tutor = document.createElement('section'); tutor.className = 'course-lesson lesson-structured';
    const fa = interactive.language === 'fa';
    tutor.dir = fa ? 'rtl' : 'ltr';
    tutor.lang = fa ? 'fa' : 'en';
    setDocumentLanguage(fa ? 'fa' : 'en');
    const progress = document.createElement('p');
    progress.textContent = `${window.t('Lesson progress')}: ${Math.min(interactive.section_index + 1, interactive.section_count)}/${interactive.section_count}`;
    setTextDirection(progress, progress.textContent);
    if (interactive.section) {
      const teaching = document.createElement('div'); teaching.className = 'course-chat-followup course-lesson-followup';
      lessonContent = teaching;
      teaching.dataset.unitId = unit.unit_id;
      teaching.dataset.lessonMode = 'interactive';
      teaching.dataset.sessionId = interactive.session_id || '';
      teaching.dataset.sectionIndex = String(interactive.section_index);
      teaching.append(progress);
      renderLesson(teaching, { teaching_language: interactive.language, sections: [interactive.section] });
      const sectionIds = interactive.section.atom_ids || [];
      renderRelatedResources(teaching, roadmap.atoms.filter(item => sectionIds.includes(item.node_id)));
      appendLessonHelp(teaching, { sections: [interactive.section] }, atom);
      tutor.append(teaching);
    }
    let feedback = null;
    if (interactive.feedback) {
      feedback = document.createElement('div'); feedback.className = 'course-chat-followup interactive-feedback';
      feedback.dataset.unitId = unit.unit_id; feedback.dataset.sessionId = interactive.session_id || '';
      feedback.dataset.sectionIndex = String(interactive.section_index); feedback.dataset.feedback = interactive.feedback;
      appendMarkdown(feedback, interactive.feedback); tutor.append(feedback);
    }
    if (interactive.hint) { const hint = document.createElement('div'); hint.className = 'course-chat-followup'; appendMarkdown(hint, interactive.hint); tutor.append(hint); }
    const interaction = document.createElement('div'); interaction.className = 'course-chat-followup';
    if (interactive.question && interactive.status === 'waiting_for_answer') {
      const question = document.createElement('div'); question.className = 'interactive-question';
      appendMarkdown(question, interactive.question); interaction.append(question);
    }
    let pending = null;
    try { pending = pendingInteractiveSubmission(unit.unit_id, interactive.session_id); }
    catch { const error = document.createElement('p'); error.textContent = window.t('Pending submission storage is unavailable.'); interaction.append(error); }
    if (pending) {
      const notice = document.createElement('p');
      notice.textContent = window.t('A previous submission has an unknown outcome. Retry it or explicitly discard it before continuing.');
      interaction.append(notice);
      interaction.append(courseButton('Retry pending submission', () => courseAction(pending.action, { unit_id: unit.unit_id, answer: pending.answer, retry_pending: true }), true));
      interaction.append(courseButton('Discard pending submission', () => discardInteractiveSubmission(unit.unit_id, interactive.session_id)));
    } else if (interactive.status === 'waiting_for_answer') {
      const input = document.createElement('textarea'); input.className = 'interactive-answer'; input.dir = 'auto'; input.maxLength = 4000;
      input.placeholder = window.t('Write your answer or question');
      input.setAttribute('aria-label', input.placeholder); interaction.append(input);
      const actions = document.createElement('div'); actions.className = 'interactive-actions';
      actions.append(courseButton('Submit answer', () => courseAction('interactive_answer', { unit_id: unit.unit_id, answer: input.value }), true));
      actions.append(courseButton('Ask for clarification', () => courseAction('interactive_clarify', { unit_id: unit.unit_id, answer: input.value })));
      interaction.append(actions);
    } else if (interactive.status === 'ready_to_continue') {
      (feedback || interaction).append(courseButton('Continue', () => courseAction('interactive_continue', { unit_id: unit.unit_id }), true));
    } else if (interactive.status === 'completed') {
      const messages = typeof activeChat === 'function' ? activeChat()?.messages || [] : [];
      if (window.lmsShell?.getView?.() === 'course' || !messages.some(message => message.kind === 'interactive_unit_result' && message.unit_id === unit.unit_id && message.session_id === interactive.session_id)) {
        const done = document.createElement('p'); done.textContent = window.t('Interactive lesson complete. You can continue to the next topic.'); interaction.append(done);
        if (!chapter.complete || chapter.quiz_complete || chapter.quiz_required === false) {
          const indices = (unit.atom_ids || []).map(id => roadmap.atoms.findIndex(item => item.node_id === id));
          const lastIndex = Math.max(-1, ...indices);
          const next = lastIndex < 0 ? null : roadmap.atoms.slice(lastIndex + 1).find(item => item.status !== 'complete');
          if (next && !next.locked) {
            const button = courseButton('Proceed to the next lesson', () => {
              const chat = activeChat();
              if (chat) chat.lessonMessageOffset = chat.messages?.length || 0;
              selectAtom(next.node_id);
              window.lmsShell?.setView?.('course');
            }, true);
            button.classList.add('btn', 'chat-completion-action');
            interaction.append(button);
          }
        }
      }
    }
    appendCourseActionError(interaction, ['interactive_start', 'interactive_continue', 'interactive_answer', 'interactive_clarify']);
    if (interaction.childNodes.length) tutor.append(interaction);
    card.append(tutor);
  } else {
    if (unit.lesson) {
      const content = document.createElement('div'); content.className = 'course-chat-followup course-lesson-followup';
      lessonContent = content;
      content.dataset.unitId = unit.unit_id;
      content.dataset.lessonMode = 'standard';
      renderLesson(content, unit.lesson);
      renderRelatedResources(content, roadmap.atoms.filter(item => unit.atom_ids.includes(item.node_id)));
      appendLessonHelp(content, unit.lesson, atom);
      card.append(content);
    }
    appendCourseActionError(card, ['interactive_start']);
  }
  const controls = document.createElement('div'); controls.className = 'course-controls';
  const teach = courseButton('Teach this unit', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title }), true);
  const startInteractive = courseButton('Interactive lesson', () => courseAction('interactive_start', { unit_id: unit.unit_id, language: window.uiLanguage || 'en' }));
  controls.hidden = Boolean(unit.lesson || unit.interactive);
  controls.append(teach, startInteractive);
  card.append(controls);
  const lessonControls = createLessonControls(unit, atom, chapter, interactive);
  if (lessonControls.childNodes.length) {
    if (lessonContent) lessonContent.append(lessonControls);
    else { lessonControls.classList.add('course-chat-followup'); card.append(lessonControls); }
  }
  appendCourseActionError(card, ['teach_unit', 'expand_atom', 'atom_test', 'socratic_test', 'unit_test', 'unit_submit']);
  if (atom.expansion) renderExpansion(card, atom.expansion);
  if (atom.test) {
    if (atom.test.mode === 'socratic') {
      renderSocraticTest(card, atom);
      renderAtomTestHistory(card, atom);
      appendNextAtomButton(card, atom);
      appendChapterQuiz(card, chapter);
      courseView.append(card);
      return;
    }
    const form = document.createElement('div'); form.className = 'atom-test';
    const testHeading = document.createElement('h3'); testHeading.textContent = window.t('Practice questions · {count} questions', { count: atom.test.questions.length }); form.append(testHeading);
    atom.test.questions.forEach((q, qIndex) => {
      const block = document.createElement('fieldset'); block.classList.add('course-chat-followup');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = window.t(q.origin === 'book' ? 'From the book' : 'Generated from the book text'); block.append(origin); }
      renderAssessmentQuestion(block, q, qIndex, 'atom', atomAnswers, renderCourse);
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.classList.add('course-chat-followup');
    submit.disabled = courseBusy || atomAnswers.filter(answer => String(answer || '').trim()).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  appendNextAtomButton(card, atom);
  if (unit.lesson && !interactive) {
    const assessment = document.createElement('section'); assessment.className = 'atom-test';
    const overview = createUnitAssessmentOverview(unit);
    if (lessonContent) {
      lessonContent.append(overview);
    } else {
      overview.classList.add('course-chat-followup');
      assessment.append(overview);
    }
    if (unit.assessment) {
      if (unitAnswerTestId !== unit.assessment.id) {
        unitAnswerTestId = unit.assessment.id;
        unitAnswers = Array(unit.assessment.questions.length).fill('');
      }
      unit.assessment.questions.forEach((question, index) => {
        const block = document.createElement('fieldset'); block.classList.add('course-chat-followup');
        renderAssessmentQuestion(block, question, index, 'unit', unitAnswers, renderCourse);
        assessment.append(block);
      });
      const submit = courseButton('Submit unit test', () => courseAction('unit_submit', { unit_id: unit.unit_id, test_id: unit.assessment.id, answers: unitAnswers }), true);
      submit.classList.add('course-chat-followup');
      submit.disabled = courseBusy || unitAnswers.filter(answer => String(answer || '').trim()).length !== unit.assessment.questions.length;
      assessment.append(submit);
    }
    card.append(assessment);
  }
  appendChapterQuiz(card, chapter);
  courseView.append(card);
}

let placementResult = null;

function renderPlacement(chapter) {
  if (roadmap.mode !== 'knowledge_graph' || !chapter?.unlocked) return false;
  if (chapter.quiz_complete) {
    if (placementResult?.chapter === chapter.title && placementResult.passed) {
      const notice = document.createElement('p'); notice.className = 'course-card';
      notice.textContent = window.t('Placement complete. This chapter is complete and the next chapter is unlocked.');
      courseView.append(notice);
    }
    return false;
  }
  const nodeAllowed = Array.isArray(chapter.placement_node_ids) && chapter.placement_node_ids.includes(selectedAtomId);
  const flow = chapter.node_placement || {};
  if (!chapter.placement_allowed && !nodeAllowed && !(flow.active && (flow.node_id === selectedAtomId || flow.blocked_id === selectedAtomId))) return false;
  const card = document.createElement('section'); card.className = 'course-card';
  const title = document.createElement('h3'); title.textContent = window.t('Check what you already know'); card.append(title);
  const explanation = document.createElement('p');
  explanation.textContent = window.t('Placement is available for material you said you already know during onboarding.');
  card.append(explanation);
  if (flow.active && (nodeAllowed || flow.node_id === selectedAtomId || flow.blocked_id === selectedAtomId)) {
    if (placementResult?.chapter === chapter.title && placementResult.mode === 'placement' && !placementResult.passed) {
      const notice = document.createElement('p'); notice.textContent = window.t('Chapter test: {score}%. Check each topic to find what to study.', { score: placementResult.score }); card.append(notice);
    }
    if (flow.test) {
      const topic = roadmap.atoms.find(item => item.node_id === flow.node_id);
      const prompt = document.createElement('p'); prompt.textContent = window.t('Topic check: {title}', { title: topic?.title || '' }); card.append(prompt);
      const quiz = document.createElement('div'); quiz.className = 'atom-test';
      flow.test.questions.forEach((question, index) => {
        const block = document.createElement('fieldset');
        renderAssessmentQuestion(block, question, index, 'placement-node', chapterAnswers, renderCourse);
        quiz.append(block);
      });
      const submit = courseButton('Submit topic answer', () => chapterAction('placement_nodes_submit', chapter.title,
        { test_id: flow.test.id, answers: chapterAnswers }), true);
      submit.disabled = courseBusy || !String(chapterAnswers[0] || '').trim();
      quiz.append(submit); card.append(quiz); courseView.append(card); return true;
    }
    const blocked = roadmap.atoms.find(item => item.node_id === flow.blocked_id);
    if (blocked && blocked.status !== 'complete') {
      const notice = document.createElement('p'); notice.textContent = window.t('Study and pass the regular test for “{title}” before the next topic check.', { title: blocked.title }); card.append(notice);
      courseView.append(card); return false;
    }
    const next = courseButton('Check next topic', () => chapterAction('placement_nodes_start', chapter.title), true);
    next.disabled = courseBusy; card.append(next); courseView.append(card); return false;
  }
  if (!chapter.placement) {
    if (placementResult?.chapter === chapter.title && placementResult.mode === 'placement' && !placementResult.passed) {
      const notice = document.createElement('p'); notice.textContent = window.t('Chapter test: {score}%. Continue studying this chapter.', { score: placementResult.score }); card.append(notice);
    }
    if (chapter.placement_allowed) {
      const start = courseButton('Take chapter test', () => chapterAction('placement_start', chapter.title), true);
      start.disabled = courseBusy; card.append(start);
    }
    if (nodeAllowed) {
      const nodes = courseButton('Check known topics one by one', () => chapterAction('placement_nodes_start', chapter.title));
      nodes.disabled = courseBusy; card.append(nodes);
    }
    courseView.append(card); return false;
  }
  const quiz = document.createElement('div'); quiz.className = 'atom-test';
  chapter.placement.questions.forEach((question, index) => {
    const block = document.createElement('fieldset');
    renderAssessmentQuestion(block, question, index, 'placement', chapterAnswers, renderCourse);
    quiz.append(block);
  });
  const submit = courseButton('Submit placement test', () => chapterAction('placement_submit', chapter.title,
    { test_id: chapter.placement.id, answers: chapterAnswers }), true);
  submit.disabled = courseBusy || chapterAnswers.filter(answer => String(answer || '').trim()).length !== chapter.placement.questions.length;
  quiz.append(submit); card.append(quiz); courseView.append(card); return true;
}

function renderCourseContent() {
  courseView.replaceChildren();
  const chat = activeChat();
  renderLearningStart();
  if (!chat?.documentId) {
    courseView.hidden = true; atomNavigator.hidden = true; atomFullList.hidden = true;
    return;
  }
  courseView.hidden = false;
  if (activeQuiz) { atomNavigator.hidden = true; atomFullList.hidden = true; renderQuiz(); return; }
  if (chat.openingChoicePending) {
    atomNavigator.hidden = true; atomFullList.hidden = true;
    courseView.replaceChildren(loadingState('Starting your course…'));
    return;
  }
  if (!roadmap) {
    atomNavigator.hidden = true; atomFullList.hidden = true;
    courseView.replaceChildren(loadingState('Loading the course atoms…'));
    return;
  }
  if (courseBusy) courseView.append(loadingState(activeCourseAction === 'socratic_reply' ? 'Your tutor is thinking…' : 'Working on your course…'));
  renderAtomNavigator();
  courseView.hidden = false;
  const linear = roadmap.mode === 'linear';
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = linear || onboardingState.status === 'complete';
  if (!chaptersMode) { renderOnboarding(); return; }
  let atom = roadmap.atoms.find(item => item.node_id === selectedAtomId);
  if (!atom) { courseView.textContent = window.t('No atoms are available in this graph.'); return; }
  const chapter = chaptersMode ? roadmap.chapters.find(item => item.title === atom.chapter) : null;
  const blockedId = chapter?.node_placement?.blocked_id;
  const blockedAtom = roadmap.atoms.find(item => item.node_id === blockedId && item.status !== 'complete');
  if (blockedAtom) { selectedAtomId = blockedId; atom = blockedAtom; }
  if (chapter && renderPlacement(chapter)) return;
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null && chapter.unlocked && !chapter.complete && !blockedAtom) {
    const key = `${chat.id}:${chat.documentId}:${chapter.title}`;
    ensureChapterPlan(chapter);
    const card = document.createElement('div'); card.className = 'course-card';
    const title = document.createElement('p'); title.textContent = window.t('Next unit: {title}', { title: atom.title }); card.append(title);
    if (atom.objective) {
      const objective = document.createElement('p'); objective.textContent = window.t('Learning objective: {objective}', { objective: displayLearningObjective(atom.objective) }); card.append(objective);
    }
    if (planBootstrapErrors.has(key)) {
      const error = document.createElement('p'); error.className = 'course-error'; error.textContent = planBootstrapErrors.get(key); card.append(error);
      card.append(courseButton('Retry', () => { planBootstrapErrors.delete(key); renderCourse(); }));
    } else card.append(loadingState('Preparing your teaching plan…'));
    courseView.append(card); return;
  }
  if (atom.locked) {
    const locked = document.createElement('p'); locked.className = 'course-error';
    locked.textContent = window.t(chapter?.unlocked
      ? 'Complete the previous teaching unit before starting this unit.'
      : 'Finish the previous chapter’s quiz to unlock this chapter.');
    courseView.append(locked);
    return;
  }
  const adaptiveUnit = !blockedAtom && chapter && Array.isArray(chapter.units) && atom.unit_id
    ? chapter.units.find(unit => unit.unit_id === atom.unit_id) : null;
  if (adaptiveUnit) { renderUnitCourse(atom, chapter, adaptiveUnit); return; }
  const card = document.createElement('div'); card.className = 'course-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  const atomStatus = window.t(atom.status.replace('_', ' '));
  heading.textContent = chaptersMode && chapter
    ? window.t('Chapter {chapter} · Atom {atom} of {count} · {status}', { chapter: chapter.index + 1, atom: chapter.atom_ids.indexOf(atom.node_id) + 1, count: chapter.atom_ids.length, status: atomStatus })
    : window.t('Stages 2–3 · Atom {atom} of {count} · {status}', { atom: roadmap.atoms.indexOf(atom) + 1, count: roadmap.atoms.length, status: atomStatus });
  const title = document.createElement('h3'); title.textContent = atom.title;
  const objective = document.createElement('p'); objective.textContent = displayLearningObjective(atom.objective);
  card.append(heading, title, objective);
  const metadata = document.createElement('div'); metadata.className = 'selected-atom-metadata';
  const metadataValues = [
    atom.type && window.t('Type: {type}', { type: atom.type }),
    atom.estimated_time_min && window.t('Estimated time: {minutes} min', { minutes: atom.estimated_time_min }),
    atom.difficulty_weight != null && window.t('Difficulty: {difficulty}', { difficulty: atom.difficulty_weight }),
    atom.prerequisites?.length && window.t('Prerequisites: {list}', { list: atom.prerequisites.join(', ') }),
    atom.source_chunk_ids?.length && window.t('Source chunks: {list}', { list: atom.source_chunk_ids.join(', ') }),
  ].filter(Boolean);
  if (metadataValues.length) { metadata.textContent = metadataValues.join(' · '); card.append(metadata); }
  const goals = !linear && Array.isArray(roadmap.onboarding?.profile?.goals)
    ? roadmap.onboarding.profile.goals : [];
  if (goals.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    note.textContent = window.t('Your plan focuses on: {goals}', { goals: goals.join(', ') });
    card.append(note);
  }
  const skipped = !linear && Array.isArray(roadmap.onboarding?.skipped) ? roadmap.onboarding.skipped : [];
  if (skipped.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    const titles = skipped.slice(0, 3).map(item => item.title).join(', ');
    note.textContent = window.t('Skipped {count} atoms that do not serve your goals: {titles}', { count: skipped.length, titles: `${titles}${skipped.length > 3 ? ', …' : ''}` });
    card.append(note);
  }
  if (chapter?.why) {
    const why = document.createElement('p'); why.className = 'quiz-origin';
    why.textContent = chapter.why; card.append(why);
  }
  if (atom.lesson) {
    const content = document.createElement('div');
    content.className = 'course-chat-followup course-lesson-followup';
    content.dataset.unitId = atom.unit_id || atom.node_id;
    content.dataset.lessonMode = 'standard';
    renderLesson(content, atom.lesson); renderRelatedResources(content, [atom]); appendAtomHelp(content, atom); card.append(content);
  }
  const controls = document.createElement('div'); controls.className = 'course-controls';
  controls.append(courseButton(atom.lesson ? 'Rework · explain again' : 'Teach this atom', () => courseAction('teach'), true));
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null) {
    controls.append(courseButton('Build teaching plan', () => courseAction('teaching_plan', { chapter: chapter.title })));
  }
  if (atom.lesson && !atom.test) {
    controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
    if (atom.socratic_eligible) controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
  }
  card.append(controls);
  appendCourseActionError(card, ['teach', 'teaching_plan', 'expand_atom', 'atom_test', 'socratic_test']);
  if (atom.test) {
    if (atom.test.mode === 'socratic') {
      renderSocraticTest(card, atom);
      renderAtomTestHistory(card, atom);
      appendNextAtomButton(card, atom);
      if (chaptersMode && chapter) appendChapterQuiz(card, chapter);
      if (roadmap.ready_for_final) {
        const final = document.createElement('div'); final.className = 'course-controls';
        final.textContent = window.t(roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.');
        if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
        if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = window.t('Download final-quiz.md'); final.append(link); }
        card.append(final);
      }
      courseView.append(card);
      return;
    }
    const form = document.createElement('div'); form.className = 'atom-test';
    const testHeading = document.createElement('h3'); testHeading.textContent = window.t('Atom test · {count} questions', { count: atom.test.questions.length }); form.append(testHeading);
    atom.test.questions.forEach((q, index) => {
      const block = document.createElement('fieldset');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = window.t(q.origin === 'book' ? 'From the book' : 'Generated from the book text'); block.append(origin); }
        renderAssessmentQuestion(block, q, index, 'atom', atomAnswers, renderCourse);
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
      submit.disabled = courseBusy || atomAnswers.filter(answer => String(answer || '').trim()).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  if (chaptersMode && chapter) {
    if (chapter.quiz) {
      const quiz = document.createElement('div'); quiz.className = 'atom-test';
      const quizHeading = document.createElement('h3');
      quizHeading.textContent = window.t('Chapter {index} quiz · {count} questions', { index: chapter.index + 1, count: chapter.quiz.questions.length });
      quiz.append(quizHeading);
      chapter.quiz.questions.forEach((q, index) => {
        const block = document.createElement('fieldset');
        if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = window.t(q.origin === 'book' ? 'From the book' : 'Generated from the book text'); block.append(origin); }
        renderAssessmentQuestion(block, q, index, 'chapter', chapterAnswers, renderCourse);
        quiz.append(block);
      });
      const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
      submit.disabled = courseBusy || chapterAnswers.filter(answer => String(answer || '').trim()).length !== chapter.quiz.questions.length;
      quiz.append(submit); card.append(quiz);
    } else if (chapter.complete && !chapter.quiz_complete && chapter.quiz_required !== false) {
      const quiz = document.createElement('div'); quiz.className = 'course-final course-chat-followup';
      quiz.textContent = window.t('Chapter {index} complete. Pass the chapter quiz to unlock the next chapter.', { index: chapter.index + 1 });
      if (window.lmsShell?.getView?.() === 'course' || chapterQuizResultIndex(activeChat(), chapter) < 0) quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
      card.append(quiz);
    }
    if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
    if (chapterResult?.review) {
      const score = document.createElement('h3'); score.textContent = window.t('Chapter quiz score: {score}%', { score: chapterResult.score }); card.append(score);
      chapterResult.review.forEach((item, index) => { const row = document.createElement('div'); row.className = 'quiz-review-row'; appendMarkdown(row, item.type === 'explanatory' ? `${index + 1}. ${window.t('Your answer: {selected} · Expected idea: {answer}', { selected: item.selected, answer: item.answer })}. ${item.explanation}` : `${index + 1}. ${window.t('Your answer: {selected} · Correct: {answer}', { selected: item.selected, answer: item.answer })}. ${item.explanation}`); card.append(row); });
      if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = window.t('Score at least 80% to unlock the next chapter.'); card.append(hint); }
    }
    if (chapter.quiz_complete && (window.lmsShell?.getView?.() === 'course' || !(activeChat()?.messages || []).some(message => message.kind === 'chapter_test_result' && message.chapter_title === chapter.title))) {
      const nextChapter = roadmap.chapters[chapter.index + 1];
      if (nextChapter) card.append(courseButton(window.t('Start chapter {index}: {title}', { index: nextChapter.index + 1, title: nextChapter.title }), () => {
        selectedAtomId = nextChapter.atom_ids[0]; atomResult = null; chapterResult = null; chapterAnswers = [];
        renderRoadmap(); renderCourse();
      }, true));
    }
  }
  appendNextAtomButton(card, atom);
  if (roadmap.ready_for_final) {
    const final = document.createElement('div'); final.className = 'course-final';
    final.textContent = window.t(roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.');
    if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
    if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = window.t('Download final-quiz.md'); final.append(link); }
    card.append(final);
  }
  courseView.append(card);
}

function restoreCourseFollowups(messages) {
  for (const bubble of messages.querySelectorAll('.agent-course-followup')) {
    if (bubble.coursePlaceholder?.isConnected) bubble.coursePlaceholder.replaceWith(bubble.firstElementChild);
    bubble.remove();
  }
}

function placeLessonMessage(messages, lesson, chat) {
  if (!lesson) return;
  const offset = Number.isSafeInteger(chat?.lessonMessageOffset) ? Math.max(0, chat.lessonMessageOffset) : 0;
  const next = [...messages.querySelectorAll('[data-chat-message-index]')]
    .find(message => Number(message.dataset.chatMessageIndex) >= offset);
  if (next) messages.insertBefore(lesson, next);
  else if (offset === 0) messages.prepend(lesson);
  else messages.append(lesson);
}

function syncLessonConversation() {
  const conversation = document.getElementById('agent-conversation');
  const courseSlot = document.getElementById('course-chat-slot');
  const standaloneSlot = document.getElementById('standalone-chat-slot');
  if (!conversation || !courseSlot || !standaloneSlot) return;
  const inCourse = window.lmsShell?.getView?.() === 'course' && Boolean(activeChat()?.documentId);
  const destination = inCourse ? courseSlot : standaloneSlot;
  if (conversation.parentElement !== destination) destination.append(conversation);
  const messages = document.getElementById('agent-messages');
  if (!messages) return;
  restoreCourseFollowups(messages);
  const content = document.getElementById('course-message-content');
  const placeholder = document.getElementById('course-message-placeholder');
  const previous = messages.querySelector('.agent-lesson-message');
  if (previous && content && placeholder) { placeholder.after(content); previous.remove(); }
  if (window.courseHelpContext && (window.courseHelpContext.chatId !== activeChat()?.id || window.courseHelpContext.documentId !== activeChat()?.documentId)) {
    window.courseHelpContext = null;
    courseSlot.hidden = true;
  }
}

function renderCourse() {
  const messages = document.getElementById('agent-messages');
  if (messages) restoreCourseFollowups(messages);
  renderCourseContent();
  syncLessonConversation();
  if (typeof renderAgentMessages === 'function') renderAgentMessages();
  // Lesson content carries its own lang/dir, but the document direction must
  // follow the interface language so a Persian lesson never flips an English UI
  // (or vice versa).
  if (typeof window !== 'undefined' && window.uiLanguage && typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = window.uiLanguage;
    document.documentElement.dir = window.uiLanguage === 'fa' ? 'rtl' : 'ltr';
  }
}

