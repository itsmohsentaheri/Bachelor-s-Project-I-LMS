function setTextDirection(element, text) {
  const value = String(text ?? '');
  element.dir = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/u.test(value) ? 'rtl'
    : /\p{L}/u.test(value) ? 'ltr' : 'rtl';
  element.classList.add('bidi-text');
}

function depthLabel(depth) {
  return depth === 'brief' ? 'Brief' : depth === 'deep' ? 'Deep' : 'Standard';
}

function appendLines(parent, title, lines) {
  if (!Array.isArray(lines) || !lines.length) return;
  const heading = document.createElement('h4'); heading.textContent = title; parent.append(heading);
  const list = document.createElement('ul');
  for (const line of lines) { const item = document.createElement('li'); appendMarkdownInline(item, line); list.append(item); }
  parent.append(list);
}

function mathElement(name, content = '') {
  const element = document.createElementNS('http://www.w3.org/1998/Math/MathML', name);
  if (content) element.textContent = content;
  return element;
}

function appendMathExpression(parent, expression, display) {
  const source = String(expression || '');
  const symbols = {
    alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ',
    lambda: 'λ', mu: 'μ', pi: 'π', rho: 'ρ', sigma: 'σ', phi: 'φ', omega: 'ω',
    Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Omega: 'Ω',
    times: '×', cdot: '·', div: '÷', pm: '±', le: '≤', leq: '≤', ge: '≥', geq: '≥',
    neq: '≠', approx: '≈', in: '∈', notin: '∉', to: '→', rightarrow: '→', leftarrow: '←',
    infinity: '∞', partial: '∂', infty: '∞', degree: '°', percent: '%',
    sum: '∑', prod: '∏', int: '∫', ldots: '…', cdots: '⋯', dots: '…',
  };
  const greekCommands = new Set([
    'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'theta', 'lambda', 'mu', 'pi',
    'rho', 'sigma', 'phi', 'omega', 'Gamma', 'Delta', 'Theta', 'Lambda', 'Pi',
    'Sigma', 'Phi', 'Omega',
  ]);
  let position = 0;
  const skipSpace = () => { while (/\s/.test(source[position] || '') && position < source.length) position += 1; };
  const readRawGroup = () => {
    skipSpace();
    if (source[position] !== '{') return source[position++] || '';
    position += 1;
    const start = position;
    let depth = 1;
    while (position < source.length && depth) {
      if (source[position] === '{') depth += 1;
      else if (source[position] === '}') depth -= 1;
      position += 1;
    }
    return source.slice(start, Math.max(start, position - 1));
  };
  const parseGroup = () => {
    skipSpace();
    if (source[position] !== '{') return parseAtom();
    position += 1;
    const group = parseSequence(true);
    if (source[position] === '}') position += 1;
    return group;
  };
  const parseAtom = () => {
    skipSpace();
    if (position >= source.length) return mathElement('mrow');
    const character = source[position++];
    if (character === '{') {
      const group = parseSequence(true);
      if (source[position] === '}') position += 1;
      return group;
    }
    if (character === '\\') {
      const command = source.slice(position).match(/^[A-Za-z]+/)?.[0];
      if (!command) {
        const escaped = source[position++] || '\\';
        return mathElement('+-=*/(),.[]'.includes(escaped) ? 'mo' : 'mi', escaped);
      }
      position += command.length;
      if (command === 'frac' || command === 'dfrac' || command === 'tfrac') {
        const fraction = mathElement('mfrac'); fraction.append(parseGroup(), parseGroup()); return fraction;
      }
      if (command === 'sqrt') {
        skipSpace();
        if (source[position] === '[') {
          position += 1; const indexStart = position;
          while (position < source.length && source[position] !== ']') position += 1;
          const index = source.slice(indexStart, position); if (source[position] === ']') position += 1;
          const root = mathElement('mroot'); root.append(parseGroup(), parseMathText(index)); return root;
        }
        const root = mathElement('msqrt'); root.append(parseGroup()); return root;
      }
      if (command === 'text' || command === 'mbox' || command === 'operatorname') {
        return mathElement('mtext', readRawGroup());
      }
      if (command === 'mathrm' || command === 'mathbf' || command === 'mathit') {
        const node = parseGroup();
        node.setAttribute('mathvariant', command === 'mathrm' ? 'normal' : command === 'mathbf' ? 'bold' : 'italic');
        return node;
      }
      if (command === 'left' || command === 'right' || command === 'displaystyle' || command === 'textstyle') return parseAtom();
      if (command === ',') { const space = mathElement('mspace'); space.setAttribute('width', '.167em'); return space; }
      if (command === ';') { const space = mathElement('mspace'); space.setAttribute('width', '.278em'); return space; }
      if (command === '!') { const space = mathElement('mspace'); space.setAttribute('width', '-.167em'); return space; }
      if (symbols[command]) return mathElement(greekCommands.has(command) ? 'mi' : 'mo', symbols[command]);
      if (/^(sin|cos|tan|log|ln|lim|max|min)$/.test(command)) return mathElement('mi', command);
      return mathElement('mi', `\\${command}`);
    }
    if (/\d/.test(character)) {
      const rest = source.slice(position).match(/^\d*(?:\.\d+)?/)?.[0] || '';
      position += rest.length; return mathElement('mn', character + rest);
    }
    if (/[A-Za-z]/.test(character)) return mathElement('mi', character);
    if (character === ' ') return mathElement('mspace');
    return mathElement('mo', character);
  };
  const parseSequence = (stopAtBrace = false) => {
    const row = mathElement('mrow');
    while (position < source.length) {
      skipSpace();
      if (position >= source.length || (stopAtBrace && source[position] === '}')) break;
      let base = parseAtom();
      let subscript = null, superscript = null;
      while (position < source.length && (source[position] === '_' || source[position] === '^')) {
        const marker = source[position++];
        const script = parseGroup();
        if (marker === '_') subscript = script; else superscript = script;
      }
      if (subscript && superscript) {
        const scripted = mathElement('msubsup'); scripted.append(base, subscript, superscript); base = scripted;
      } else if (subscript) {
        const scripted = mathElement('msub'); scripted.append(base, subscript); base = scripted;
      } else if (superscript) {
        const scripted = mathElement('msup'); scripted.append(base, superscript); base = scripted;
      }
      row.append(base);
    }
    return row.childNodes.length === 1 ? row.firstChild : row;
  };
  const parseMathText = (value) => {
    const group = mathElement('mn', value);
    return group;
  };

  const math = mathElement('math');
  math.setAttribute('display', display ? 'block' : 'inline');
  math.setAttribute('dir', 'ltr');
  math.classList.add('math-expression');
  math.append(parseSequence());
  parent.append(math);
}

function appendMarkdownStyledText(parent, text) {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\n]+\*|_[^_\n]+_)/g;
  let cursor = 0;
  for (const match of String(text).matchAll(pattern)) {
    if (match.index > cursor) parent.append(document.createTextNode(text.slice(cursor, match.index)));
    const token = match[0];
    let node;
    if (token.startsWith('**') || token.startsWith('__')) {
      node = document.createElement('strong'); node.textContent = token.slice(2, -2);
    } else if (token.startsWith('`')) {
      node = document.createElement('code'); node.dir = 'ltr'; node.textContent = token.slice(1, -1);
    } else {
      node = document.createElement('em'); node.textContent = token.slice(1, -1);
    }
    parent.append(node);
    cursor = match.index + token.length;
  }
  if (cursor < text.length) parent.append(document.createTextNode(text.slice(cursor)));
}

function appendMarkdownInline(parent, text) {
  const source = String(text || '');
  setTextDirection(parent, source);
  const pattern = /`[^`\n]+`|\\\[([\s\S]*?)\\\]|\\\(([\s\S]*?)\\\)|(?<!\\)\$\$([\s\S]*?)\$\$|(?<!\\)\$(?!\s|\$)([^$\n]*?\S)(?<!\\)\$(?!\d)/g;
  let cursor = 0;
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) appendMarkdownStyledText(parent, source.slice(cursor, match.index));
    if (match[0].startsWith('`')) {
      appendMarkdownStyledText(parent, match[0]);
    } else {
      const display = match[1] !== undefined || match[3] !== undefined;
      appendMathExpression(parent, match[1] ?? match[2] ?? match[3] ?? match[4], display);
    }
    cursor = match.index + match[0].length;
  }
  if (cursor < source.length) appendMarkdownStyledText(parent, source.slice(cursor));
}

function appendMarkdown(parent, markdown) {
  const lines = String(markdown || '').replace(/\r\n?/g, '\n').split('\n');
  const isBlockStart = (line) => /^(#{1,6}\s|\s*[-*+]\s+|\s*\d+\.\s+|>\s?|```|---+\s*$)/.test(line);
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }
    if (line.startsWith('```')) {
      index += 1;
      const code = [];
      while (index < lines.length && !lines[index].startsWith('```')) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      const pre = document.createElement('pre'); const body = document.createElement('code');
      pre.dir = 'ltr'; body.textContent = code.join('\n'); pre.append(body); parent.append(pre); continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      const element = document.createElement(`h${Math.min(6, Math.max(2, heading[1].length + 1))}`);
      appendMarkdownInline(element, heading[2]); parent.append(element); index += 1; continue;
    }
    if (/^\s*[-*+]\s+/.test(line) || /^\s*\d+\.\s+/.test(line)) {
      const ordered = /^\s*\d+\.\s+/.test(line);
      const list = document.createElement(ordered ? 'ol' : 'ul');
      while (index < lines.length && (ordered ? /^\s*\d+\.\s+/ : /^\s*[-*+]\s+/).test(lines[index])) {
        const item = document.createElement('li');
        appendMarkdownInline(item, lines[index++].replace(/^\s*(?:[-*+]|\d+\.)\s+/, ''));
        list.append(item);
      }
      setTextDirection(list, list.textContent);
      parent.append(list); continue;
    }
    if (/^>\s?/.test(line)) {
      const quote = document.createElement('blockquote');
      while (index < lines.length && /^>\s?/.test(lines[index])) {
        const paragraph = document.createElement('p');
        appendMarkdownInline(paragraph, lines[index++].replace(/^>\s?/, ''));
        quote.append(paragraph);
      }
      parent.append(quote); continue;
    }
    if (/^---+\s*$/.test(line)) { parent.append(document.createElement('hr')); index += 1; continue; }
    const paragraph = document.createElement('p');
    const parts = [];
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines[index])) parts.push(lines[index++].trim());
    if (!parts.length) { parts.push(lines[index++].trim()); }
    appendMarkdownInline(paragraph, parts.join(' ')); parent.append(paragraph);
  }
}

function lessonMarkdown(content, title) {
  const text = String(content || '').trim();
  if (!text) return '';
  if (/^(?:#{1,6}\s|\s*[-*+]\s+|\s*\d+\.\s+)/m.test(text)) return text;
  return `# ${title || 'Lesson'}\n\n## Explanation\n\n${text}`;
}

function renderLesson(card, lesson) {
  if (!lesson) return;
  if (typeof lesson === 'string') {
    const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
    appendMarkdown(box, lessonMarkdown(lesson, 'Lesson')); card.append(box); return;
  }
  if (lesson.format === 'plain' || lesson.format === 'markdown') {
    const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
    if (Array.isArray(lesson.warnings) && lesson.warnings.length) {
      const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.textContent = lesson.warnings.join(' '); box.append(warn);
    }
    const content = lesson.markdown || lesson.sections?.[0]?.content || '';
    appendMarkdown(box, lessonMarkdown(content, lesson.title)); card.append(box); return;
  }
  const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
  if (Array.isArray(lesson.warnings) && lesson.warnings.length) {
    const warn = document.createElement('div'); warn.className = 'lesson-warning'; warn.textContent = lesson.warnings.join(' '); box.append(warn);
  }
  if (lesson.introduction) appendMarkdown(box, lesson.introduction);
  for (const section of lesson.sections || []) {
    const sec = document.createElement('section'); sec.className = 'lesson-section';
    const title = document.createElement('h4'); appendMarkdownInline(title, section.title || 'Section'); sec.append(title);
    if (Array.isArray(section.atom_ids) && section.atom_ids.length) {
      const meta = document.createElement('div'); meta.className = 'lesson-atoms'; meta.textContent = `Teaches: ${section.atom_ids.join(', ')}`; sec.append(meta);
    }
    appendMarkdown(sec, section.content || '');
    if (Array.isArray(section.formulas) && section.formulas.length) {
      const formula = document.createElement('pre'); formula.className = 'lesson-formula'; formula.dir = 'ltr'; formula.textContent = section.formulas.join('\n'); sec.append(formula);
    }
    appendLines(sec, 'Examples', section.examples);
    if (Array.isArray(section.source_refs) && section.source_refs.length) {
      const src = document.createElement('div'); src.className = 'lesson-sources'; src.textContent = `Sources: ${section.source_refs.join(', ')}`; sec.append(src);
    }
    box.append(sec);
  }
  appendLines(box, 'Worked examples', lesson.worked_examples);
  appendLines(box, 'Common mistakes', lesson.common_mistakes);
  appendLines(box, 'Summary', lesson.summary);
  appendLines(box, 'Key takeaways', lesson.key_takeaways);
  if (Array.isArray(lesson.sources) && lesson.sources.length) {
    const src = document.createElement('div'); src.className = 'lesson-sources';
    src.textContent = `Sources: ${lesson.sources.map(item => item.ref || `Page ${item.page}`).join(', ')}`;
    box.append(src);
  }
  card.append(box);
}

function renderExpansion(card, expansion) {
  const box = document.createElement('div'); box.className = 'course-lesson lesson-structured';
  const heading = document.createElement('h4'); heading.textContent = 'Extra explanation'; box.append(heading);
  if (expansion.introduction) { const intro = document.createElement('p'); appendMarkdownInline(intro, expansion.introduction); box.append(intro); }
  appendLines(box, 'Key points', expansion.key_points);
  if (expansion.example) { const example = document.createElement('p'); appendMarkdownInline(example, `Example: ${expansion.example}`); box.append(example); }
  if (expansion.practice) { const practice = document.createElement('p'); appendMarkdownInline(practice, `Practice: ${expansion.practice}`); box.append(practice); }
  if (expansion.answer) { const answer = document.createElement('p'); appendMarkdownInline(answer, `Answer: ${expansion.answer}`); box.append(answer); }
  if (expansion.content) { const content = document.createElement('p'); appendMarkdownInline(content, expansion.content); box.append(content); }
  card.append(box);
}

function renderAssessmentQuestion(block, q, index, name, answers, onAnswer) {
  const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
  if (q.type === 'explanatory') {
    const response = document.createElement('textarea'); response.rows = 4; response.maxLength = 5000;
    response.className = 'quiz-response'; response.dir = 'auto'; response.placeholder = 'Write your explanation…';
    response.setAttribute('aria-label', `Answer to question ${index + 1}`); response.value = answers[index] || '';
    response.addEventListener('input', () => {
      answers[index] = response.value;
      const submit = block.closest('.atom-test')?.querySelector('button[type="button"]');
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

function appendChapterQuiz(card, chapter) {
  if (chapter.quiz) {
    const quiz = document.createElement('div'); quiz.className = 'atom-test';
    const quizHeading = document.createElement('h3');
    quizHeading.textContent = `Chapter ${chapter.index + 1} quiz · ${chapter.quiz.questions.length} questions`;
    quiz.append(quizHeading);
    chapter.quiz.questions.forEach((q, index) => {
      const block = document.createElement('fieldset');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      renderAssessmentQuestion(block, q, index, 'chapter', chapterAnswers, renderCourse);
      quiz.append(block);
    });
    const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
    submit.disabled = courseBusy || chapterAnswers.filter(answer => String(answer || '').trim()).length !== chapter.quiz.questions.length;
    quiz.append(submit); card.append(quiz);
  } else if (chapter.complete && !chapter.quiz_complete) {
    const quiz = document.createElement('div'); quiz.className = 'course-final';
    quiz.textContent = `Chapter ${chapter.index + 1} complete. Pass the chapter quiz to unlock the next chapter.`;
    quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
    card.append(quiz);
  }
  if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
  if (chapterResult?.review) {
    const score = document.createElement('h3'); score.textContent = `Chapter quiz score: ${chapterResult.score}%`; card.append(score);
    chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); appendMarkdownInline(row, item.type === 'explanatory' ? `${index + 1}. Your answer: ${item.selected} · Expected idea: ${item.answer}. ${item.explanation}` : `${index + 1}. Your answer: ${item.selected} · Correct: ${item.answer}. ${item.explanation}`); card.append(row); });
    if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = 'Score at least 80% to unlock the next chapter.'; card.append(hint); }
  }
  if (chapter.quiz_complete) {
    const nextChapter = roadmap.chapters[chapter.index + 1];
    if (nextChapter) card.append(courseButton(`Start chapter ${nextChapter.index + 1}: ${nextChapter.title}`, () => {
      selectedAtomId = nextChapter.atom_ids[0]; selectedUnitId = null; atomResult = null; chapterResult = null; chapterAnswers = [];
      renderRoadmap(); renderCourse();
    }, true));
  }
}

function ensureChapterPlan(chapter) {
  const chat = activeChat();
  if (!chat?.documentId || courseBusy || !roadmap?.adaptive?.enabled) return;
  const key = `${chat.id}:${chat.documentId}:${chapter.title}`;
  if (planBootstraps.has(key)) return;
  planBootstraps.add(key);
  roadmapRequest('teaching_plan', { chapter: chapter.title })
    .then(result => {
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId) return;
      rememberRoadmap(chat, result); renderRoadmap(); renderCourse();
    })
    .catch(error => { roadmapCaption.textContent = error.message; errorNotification(error.message); });
}

function renderSocraticTest(card, atom) {
  const test = atom.test;
  const form = document.createElement('section'); form.className = 'atom-test socratic-test';
  const heading = document.createElement('h3');
  heading.textContent = `Socratic learning · Question ${test.question_index + 1} of ${test.question_count}`;
  form.append(heading);
  const intro = document.createElement('p'); intro.className = 'socratic-instructions';
  intro.textContent = 'Explain your thinking. Your tutor will ask a follow-up, then score your understanding.';
  form.append(intro);
  (test.dialogue || []).forEach((item, index) => {
    const block = document.createElement('div'); block.className = 'socratic-dialogue';
    block.append(
      socraticMessage(`Tutor · Question ${index + 1}`, item.question, 'tutor'),
      socraticMessage('You', item.answer, 'learner'),
      socraticMessage('Tutor · Follow-up', item.probe, 'tutor'),
      socraticMessage('You · Reflection', item.reflection, 'learner'),
    );
    form.append(block);
  });
  if (test.phase === 'probe') {
    form.append(socraticMessage('You · Your previous answer', test.current_answer, 'learner'));
    form.append(socraticMessage('Tutor · Feedback', test.feedback || 'Thanks for sharing your reasoning.', 'tutor'));
    form.append(socraticMessage('Tutor · Follow-up question', test.probe || 'What evidence supports your answer?', 'tutor follow-up'));
  } else {
    form.append(socraticMessage('Tutor · Question', test.question || 'Explain this idea in your own words.', 'tutor prompt'));
  }
  const input = document.createElement('textarea');
  input.rows = 4; input.maxLength = 3000; input.dir = 'auto'; input.placeholder = 'Write your answer…';
  input.setAttribute('aria-label', 'Your Socratic answer'); form.append(input);
  const switchControls = document.createElement('div'); switchControls.className = 'socratic-switch-controls';
  switchControls.append(courseButton('Switch to standard test', () => courseAction('atom_test', { replace: true })));
  appendCourseActionError(switchControls, ['atom_test']); form.append(switchControls);
  const submit = courseButton(test.phase === 'probe' && test.question_index + 1 === test.question_count ? 'Finish Socratic assessment' : 'Continue',
    () => courseAction('socratic_reply', { test_id: test.id, answer: input.value }), true);
  submit.disabled = courseBusy; form.append(submit);
  appendCourseActionError(form, ['socratic_reply']);
  card.append(form);
}

function renderUnitCourse(atom, chapter, unit) {
  const card = document.createElement('div'); card.className = 'course-card';
  const index = chapter.units.findIndex(item => item.unit_id === unit.unit_id);
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = `Chapter ${chapter.index + 1} · Unit ${index + 1} of ${chapter.units.length} · ${unit.status.replace('_', ' ')}`;
  card.append(heading);
  const title = document.createElement('h3'); title.textContent = unit.title; card.append(title);
  const meta = document.createElement('div'); meta.className = 'unit-meta';
  const depth = document.createElement('span'); depth.className = `depth-badge ${unit.teaching_depth}`; depth.textContent = depthLabel(unit.teaching_depth);
  const minutes = document.createElement('span'); minutes.textContent = `${unit.estimated_minutes} min`;
  const concepts = document.createElement('span'); concepts.textContent = `${unit.atom_ids.length} concept${unit.atom_ids.length === 1 ? '' : 's'}`;
  meta.append(depth, minutes, concepts);
  if (unit.optional_enrichment) { const optional = document.createElement('span'); optional.textContent = 'Optional enrichment'; meta.append(optional); }
  card.append(meta);
  if (chapter.plan?.stale) { const warn = document.createElement('p'); warn.className = 'lesson-warning'; warn.textContent = 'This teaching plan may be out of date; your progress is preserved.'; card.append(warn); }
  const progress = roadmap.progress || {};
  const dual = document.createElement('p'); dual.className = 'progress-dual';
  dual.textContent = `Teaching units: ${progress.units_complete ?? 0}/${progress.units_total ?? chapter.units.length} completed · Learning atoms: ${progress.atoms_complete ?? 0}/${progress.atoms_total ?? roadmap.atoms.length} mastered`;
  card.append(dual);
  const list = document.createElement('div'); list.className = 'concept-list';
  const listTitle = document.createElement('h4'); listTitle.textContent = 'Concepts in this unit'; list.append(listTitle);
  const chips = document.createElement('div'); chips.className = 'atom-chips';
  for (const atomId of unit.atom_ids) {
    const item = roadmap.atoms.find(candidate => candidate.node_id === atomId);
    if (!item) continue;
    const chip = document.createElement('button'); chip.type = 'button';
    chip.className = `atom-chip${item.node_id === selectedAtomId ? ' selected' : ''}${item.status === 'complete' ? ' complete' : ''}`;
    const score = item.score != null ? ` · ${item.score}%` : '';
    chip.textContent = `${item.title} · ${item.status.replace('_', ' ')}${score}`;
    chip.disabled = courseBusy || item.locked;
    chip.addEventListener('click', () => {
      selectedAtomId = item.node_id; selectedUnitId = unit.unit_id;
      atomAnswers = []; atomResult = null; renderRoadmap(); renderCourse();
    });
    chips.append(chip);
  }
  list.append(chips); card.append(list);
  const interactive = unit.interactive;
  if (interactive) {
    const tutor = document.createElement('section'); tutor.className = 'course-lesson lesson-structured';
    tutor.dir = interactive.language === 'fa' ? 'rtl' : 'ltr';
    const fa = interactive.language === 'fa';
    const progress = document.createElement('p');
    progress.textContent = `${fa ? 'پیشرفت درس' : 'Lesson progress'}: ${Math.min(interactive.section_index + 1, interactive.section_count)}/${interactive.section_count}`;
    tutor.append(progress);
    if (interactive.section) renderLesson(tutor, { sections: [interactive.section] });
    if (interactive.question && interactive.status === 'waiting_for_answer') appendMarkdown(tutor, interactive.question);
    if (interactive.feedback) appendMarkdown(tutor, interactive.feedback);
    if (interactive.hint) appendMarkdown(tutor, interactive.hint);
    let pending = null;
    try { pending = pendingInteractiveSubmission(unit.unit_id, interactive.session_id); }
    catch { const error = document.createElement('p'); error.textContent = fa ? 'دسترسی به پاسخ ذخیره‌شده ممکن نیست.' : 'Pending submission storage is unavailable.'; tutor.append(error); }
    if (pending) {
      const notice = document.createElement('p');
      notice.textContent = fa ? 'یک درخواست نامشخص باقی مانده است. ابتدا آن را دوباره ارسال یا حذف کنید.' : 'A previous submission has an unknown outcome. Retry it or explicitly discard it before continuing.';
      tutor.append(notice);
      tutor.append(courseButton(fa ? 'ارسال دوباره درخواست' : 'Retry pending submission', () => courseAction(pending.action, { unit_id: unit.unit_id, answer: pending.answer, retry_pending: true }), true));
      tutor.append(courseButton(fa ? 'حذف درخواست و شروع دوباره' : 'Discard pending submission', () => discardInteractiveSubmission(unit.unit_id, interactive.session_id)));
    } else if (interactive.status === 'waiting_for_answer') {
      const input = document.createElement('textarea'); input.dir = 'auto'; input.maxLength = 4000;
      input.placeholder = fa ? 'پاسخ یا پرسش خود را بنویسید' : 'Write your answer or question'; tutor.append(input);
      tutor.append(courseButton(fa ? 'ارسال پاسخ' : 'Submit answer', () => courseAction('interactive_answer', { unit_id: unit.unit_id, answer: input.value }), true));
      tutor.append(courseButton(fa ? 'پرسش برای توضیح بیشتر' : 'Ask for clarification', () => courseAction('interactive_clarify', { unit_id: unit.unit_id, answer: input.value })));
    } else if (interactive.status === 'ready_to_continue') {
      tutor.append(courseButton(fa ? 'ادامه' : 'Continue', () => courseAction('interactive_continue', { unit_id: unit.unit_id }), true));
    } else if (interactive.status === 'completed') {
      const done = document.createElement('p'); done.textContent = fa ? 'درس تعاملی پایان یافت. آزمون موضوع را انجام دهید.' : 'Interactive lesson complete. Take the concept test next.'; tutor.append(done);
    }
    appendCourseActionError(tutor, ['interactive_start', 'interactive_continue', 'interactive_answer', 'interactive_clarify']);
    card.append(tutor);
  } else {
    renderLesson(card, unit.lesson);
    const language = document.createElement('select');
    for (const [value, label] of [['en', 'English'], ['fa', 'فارسی']]) { const option = document.createElement('option'); option.value = value; option.textContent = label; language.append(option); }
    if (['fa', 'en'].includes(unit.lesson?.teaching_language)) language.value = unit.lesson.teaching_language;
    language.setAttribute('aria-label', 'Teaching language'); card.append(language);
    card.append(courseButton('Start interactive lesson', () => courseAction('interactive_start', { unit_id: unit.unit_id, language: language.value }), true));
    appendCourseActionError(card, ['interactive_start']);
  }
  const controls = document.createElement('div'); controls.className = 'course-controls';
  if (!unit.lesson) {
    controls.append(courseButton('Teach this unit', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title }), true));
  } else {
    controls.append(courseButton('Rework · explain again', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title, force: true })));
    if (!atom.test) {
      controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
      if (atom.socratic_eligible) controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
    }
  }
  const weak = (atom.score != null && atom.score < 80) || atom.status === 'needs_review';
  if (unit.lesson && weak) controls.append(courseButton('Explain this concept more', () => courseAction('expand_atom', { node_id: atom.node_id, reason: 'review' })));
  card.append(controls);
  appendCourseActionError(card, ['teach_unit', 'expand_atom', 'atom_test', 'socratic_test']);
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
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test · ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, qIndex) => {
      const block = document.createElement('fieldset');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      renderAssessmentQuestion(block, q, qIndex, 'atom', atomAnswers, renderCourse);
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.disabled = courseBusy || atomAnswers.filter(answer => String(answer || '').trim()).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  appendNextAtomButton(card, atom);
  appendChapterQuiz(card, chapter);
  courseView.append(card);
}

let placementResult = null;

function renderPlacement(chapter) {
  if (roadmap.mode !== 'knowledge_graph' || !chapter?.unlocked) return false;
  if (chapter.quiz_complete) {
    if (placementResult?.chapter === chapter.title && placementResult.passed) {
      const notice = document.createElement('p'); notice.className = 'course-card';
      notice.textContent = 'Placement complete. This chapter is complete and the next chapter is unlocked.';
      courseView.append(notice);
    }
    return false;
  }
  const nodeAllowed = Array.isArray(chapter.placement_node_ids) && chapter.placement_node_ids.includes(selectedAtomId);
  const flow = chapter.node_placement || {};
  if (!chapter.placement_allowed && !nodeAllowed && !(flow.active && (flow.node_id === selectedAtomId || flow.blocked_id === selectedAtomId))) return false;
  const card = document.createElement('section'); card.className = 'course-card';
  const title = document.createElement('h3'); title.textContent = 'Check what you already know'; card.append(title);
  const explanation = document.createElement('p');
  explanation.textContent = 'Placement is available for material you said you already know during onboarding.';
  card.append(explanation);
  if (flow.active && (nodeAllowed || flow.node_id === selectedAtomId || flow.blocked_id === selectedAtomId)) {
    if (placementResult?.chapter === chapter.title && placementResult.mode === 'placement' && !placementResult.passed) {
      const notice = document.createElement('p'); notice.textContent = `Chapter test: ${placementResult.score}%. Check each topic to find what to study.`; card.append(notice);
    }
    if (flow.test) {
      const topic = roadmap.atoms.find(item => item.node_id === flow.node_id);
      const prompt = document.createElement('p'); prompt.textContent = `Topic check: ${topic?.title || ''}`; card.append(prompt);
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
      const notice = document.createElement('p'); notice.textContent = `Study and pass the regular test for “${blocked.title}” before the next topic check.`; card.append(notice);
      courseView.append(card); return false;
    }
    const next = courseButton('Check next topic', () => chapterAction('placement_nodes_start', chapter.title), true);
    next.disabled = courseBusy; card.append(next); courseView.append(card); return false;
  }
  if (!chapter.placement) {
    if (placementResult?.chapter === chapter.title && placementResult.mode === 'placement' && !placementResult.passed) {
      const notice = document.createElement('p'); notice.textContent = `Chapter test: ${placementResult.score}%. Continue studying this chapter.`; card.append(notice);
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

function renderCourse() {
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
  if (showAtomList) { courseView.hidden = true; return; }
  courseView.hidden = false;
  const linear = roadmap.mode === 'linear';
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = linear || onboardingState.status === 'complete';
  if (!chaptersMode) { renderOnboarding(); return; }
  let atom = roadmap.atoms.find(item => item.node_id === selectedAtomId);
  if (!atom) { courseView.textContent = 'No atoms are available in this graph.'; return; }
  const chapter = chaptersMode ? roadmap.chapters.find(item => item.title === atom.chapter) : null;
  const blockedId = chapter?.node_placement?.blocked_id;
  const blockedAtom = roadmap.atoms.find(item => item.node_id === blockedId && item.status !== 'complete');
  if (blockedAtom) { selectedAtomId = blockedId; atom = blockedAtom; }
  if (chapter && renderPlacement(chapter)) return;
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null && chapter.unlocked && !chapter.complete && !blockedAtom) ensureChapterPlan(chapter);
  const adaptiveUnit = !blockedAtom && chapter && Array.isArray(chapter.units) && atom.unit_id
    ? chapter.units.find(unit => unit.unit_id === atom.unit_id) : null;
  if (adaptiveUnit) { renderUnitCourse(atom, chapter, adaptiveUnit); return; }
  const card = document.createElement('div'); card.className = 'course-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = chaptersMode && chapter
    ? `Chapter ${chapter.index + 1} · Atom ${chapter.atom_ids.indexOf(atom.node_id) + 1} of ${chapter.atom_ids.length} · ${atom.status.replace('_', ' ')}`
    : `Stages 2–3 · Atom ${roadmap.atoms.indexOf(atom) + 1} of ${roadmap.atoms.length} · ${atom.status.replace('_', ' ')}`;
  const title = document.createElement('h3'); title.textContent = atom.title;
  const objective = document.createElement('p'); objective.textContent = atom.objective;
  card.append(heading, title, objective);
  const metadata = document.createElement('div'); metadata.className = 'selected-atom-metadata';
  const metadataValues = [
    atom.type && `Type: ${atom.type}`,
    atom.estimated_time_min && `Estimated time: ${atom.estimated_time_min} min`,
    atom.difficulty_weight != null && `Difficulty: ${atom.difficulty_weight}`,
    atom.prerequisites?.length && `Prerequisites: ${atom.prerequisites.join(', ')}`,
    atom.source_chunk_ids?.length && `Source chunks: ${atom.source_chunk_ids.join(', ')}`,
  ].filter(Boolean);
  if (metadataValues.length) { metadata.textContent = metadataValues.join(' · '); card.append(metadata); }
  const goals = !linear && Array.isArray(roadmap.onboarding?.profile?.goals)
    ? roadmap.onboarding.profile.goals : [];
  if (goals.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    note.textContent = `Your plan focuses on: ${goals.join(', ')}`;
    card.append(note);
  }
  const skipped = !linear && Array.isArray(roadmap.onboarding?.skipped) ? roadmap.onboarding.skipped : [];
  if (skipped.length) {
    const note = document.createElement('p'); note.className = 'quiz-origin';
    const titles = skipped.slice(0, 3).map(item => item.title).join(', ');
    note.textContent = `Skipped ${skipped.length} atom${skipped.length === 1 ? '' : 's'} that do not serve your goals: ${titles}${skipped.length > 3 ? ', …' : ''}`;
    card.append(note);
  }
  if (chapter?.why) {
    const why = document.createElement('p'); why.className = 'quiz-origin';
    why.textContent = chapter.why; card.append(why);
  }
  if (atom.locked) {
    const locked = document.createElement('p'); locked.className = 'course-error';
    locked.textContent = 'Finish the previous chapter’s quiz to unlock this chapter.';
    card.append(locked); courseView.append(card); return;
  }
  if (atom.lesson) renderLesson(card, atom.lesson);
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
        final.textContent = roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.';
        if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
        if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = 'Download final-quiz.md'; final.append(link); }
        card.append(final);
      }
      courseView.append(card);
      return;
    }
    const form = document.createElement('div'); form.className = 'atom-test';
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test · ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, index) => {
      const block = document.createElement('fieldset');
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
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
      quizHeading.textContent = `Chapter ${chapter.index + 1} quiz · ${chapter.quiz.questions.length} questions`;
      quiz.append(quizHeading);
      chapter.quiz.questions.forEach((q, index) => {
        const block = document.createElement('fieldset');
        if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
        renderAssessmentQuestion(block, q, index, 'chapter', chapterAnswers, renderCourse);
        quiz.append(block);
      });
      const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
      submit.disabled = courseBusy || chapterAnswers.filter(answer => String(answer || '').trim()).length !== chapter.quiz.questions.length;
      quiz.append(submit); card.append(quiz);
    } else if (chapter.complete && !chapter.quiz_complete) {
      const quiz = document.createElement('div'); quiz.className = 'course-final';
      quiz.textContent = `Chapter ${chapter.index + 1} complete. Pass the chapter quiz to unlock the next chapter.`;
      quiz.append(courseButton('Start chapter quiz', () => chapterAction('chapter_quiz', chapter.title), true));
      card.append(quiz);
    }
    if (chapterResult?.error) { const error = document.createElement('p'); error.className = 'course-error'; error.textContent = chapterResult.error; card.append(error); }
    if (chapterResult?.review) {
      const score = document.createElement('h3'); score.textContent = `Chapter quiz score: ${chapterResult.score}%`; card.append(score);
      chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); appendMarkdownInline(row, item.type === 'explanatory' ? `${index + 1}. Your answer: ${item.selected} · Expected idea: ${item.answer}. ${item.explanation}` : `${index + 1}. Your answer: ${item.selected} · Correct: ${item.answer}. ${item.explanation}`); card.append(row); });
      if (!chapter.quiz_complete) { const hint = document.createElement('p'); hint.textContent = 'Score at least 80% to unlock the next chapter.'; card.append(hint); }
    }
    if (chapter.quiz_complete) {
      const nextChapter = roadmap.chapters[chapter.index + 1];
      if (nextChapter) card.append(courseButton(`Start chapter ${nextChapter.index + 1}: ${nextChapter.title}`, () => {
        selectedAtomId = nextChapter.atom_ids[0]; atomResult = null; chapterResult = null; chapterAnswers = [];
        renderRoadmap(); renderCourse();
      }, true));
    }
  }
  appendNextAtomButton(card, atom);
  if (roadmap.ready_for_final) {
    const final = document.createElement('div'); final.className = 'course-final';
    final.textContent = roadmap.final_complete ? 'Final quiz complete. Your final-quiz.md is available below.' : 'All atoms complete. Take the final agent quiz.';
    if (!roadmap.final_complete) final.append(courseButton('Take final quiz', () => startQuiz(true), true));
    if (roadmap.final_complete) { const link = document.createElement('a'); link.href = `/api/agent/quiz-report?chat_id=${encodeURIComponent(activeChat().id)}&document_id=${encodeURIComponent(activeChat().documentId)}&kind=final`; link.download = 'final-quiz.md'; link.textContent = 'Download final-quiz.md'; final.append(link); }
    card.append(final);
  }
  courseView.append(card);
}

