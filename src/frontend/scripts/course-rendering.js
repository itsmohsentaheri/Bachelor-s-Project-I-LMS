function depthLabel(depth) {
  return depth === 'brief' ? 'Brief' : depth === 'deep' ? 'Deep' : 'Standard';
}

function appendLines(parent, title, lines) {
  if (!Array.isArray(lines) || !lines.length) return;
  const heading = document.createElement('h4'); heading.textContent = title; parent.append(heading);
  const list = document.createElement('ul');
  for (const line of lines) { const item = document.createElement('li'); item.textContent = line; list.append(item); }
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
    alpha: 'Î±', beta: 'Î²', gamma: 'Î³', delta: 'Î´', epsilon: 'Îµ', theta: 'Î¸',
    lambda: 'Î»', mu: 'Î¼', pi: 'Ï€', rho: 'Ï', sigma: 'Ïƒ', phi: 'Ï†', omega: 'Ï‰',
    Gamma: 'Î“', Delta: 'Î”', Theta: 'Î˜', Lambda: 'Î›', Pi: 'Î ', Sigma: 'Î£', Phi: 'Î¦', Omega: 'Î©',
    times: 'Ã—', cdot: 'Â·', div: 'Ã·', pm: 'Â±', le: 'â‰¤', leq: 'â‰¤', ge: 'â‰¥', geq: 'â‰¥',
    neq: 'â‰ ', approx: 'â‰ˆ', in: 'âˆˆ', notin: 'âˆ‰', to: 'â†’', rightarrow: 'â†’', leftarrow: 'â†',
    infinity: 'âˆž', partial: 'âˆ‚', infty: 'âˆž', degree: 'Â°', percent: '%',
    sum: 'âˆ‘', prod: 'âˆ', int: 'âˆ«', ldots: 'â€¦', cdots: 'â‹¯', dots: 'â€¦',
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
      node = document.createElement('code'); node.textContent = token.slice(1, -1);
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
  const pattern = /\\\[([\s\S]*?)\\\]|\\\(([\s\S]*?)\\\)|\$\$([\s\S]*?)\$\$/g;
  let cursor = 0;
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) appendMarkdownStyledText(parent, source.slice(cursor, match.index));
    const display = match[1] !== undefined || match[3] !== undefined;
    appendMathExpression(parent, match[1] ?? match[2] ?? match[3], display);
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
      body.textContent = code.join('\n'); pre.append(body); parent.append(pre); continue;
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
    const title = document.createElement('h4'); title.textContent = section.title || 'Section'; sec.append(title);
    if (Array.isArray(section.atom_ids) && section.atom_ids.length) {
      const meta = document.createElement('div'); meta.className = 'lesson-atoms'; meta.textContent = `Teaches: ${section.atom_ids.join(', ')}`; sec.append(meta);
    }
    appendMarkdown(sec, section.content || '');
    if (Array.isArray(section.formulas) && section.formulas.length) {
      const formula = document.createElement('pre'); formula.className = 'lesson-formula'; formula.textContent = section.formulas.join('\n'); sec.append(formula);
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
  if (expansion.introduction) { const intro = document.createElement('p'); intro.textContent = expansion.introduction; box.append(intro); }
  appendLines(box, 'Key points', expansion.key_points);
  if (expansion.example) { const example = document.createElement('p'); example.textContent = `Example: ${expansion.example}`; box.append(example); }
  if (expansion.practice) { const practice = document.createElement('p'); practice.textContent = `Practice: ${expansion.practice}`; box.append(practice); }
  if (expansion.answer) { const answer = document.createElement('p'); answer.textContent = `Answer: ${expansion.answer}`; box.append(answer); }
  if (expansion.content) { const content = document.createElement('p'); content.textContent = expansion.content; box.append(content); }
  card.append(box);
}

function appendChapterQuiz(card, chapter) {
  if (chapter.quiz) {
    const quiz = document.createElement('div'); quiz.className = 'atom-test';
    const quizHeading = document.createElement('h3');
    quizHeading.textContent = `Chapter ${chapter.index + 1} quiz Â· ${chapter.quiz.questions.length} questions`;
    quiz.append(quizHeading);
    chapter.quiz.questions.forEach((q, index) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `chapter-${index}`; radio.value = letter; radio.checked = chapterAnswers[index] === letter;
        radio.addEventListener('change', () => { chapterAnswers[index] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      quiz.append(block);
    });
    const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
    submit.disabled = courseBusy || chapterAnswers.filter(Boolean).length !== chapter.quiz.questions.length;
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
    chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); row.textContent = `${index + 1}. Your answer: ${item.selected} Â· Correct: ${item.answer}. ${item.explanation}`; card.append(row); });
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
    .catch(error => { roadmapCaption.textContent = error.message; });
}

function renderSocraticTest(card, atom) {
  const test = atom.test;
  const form = document.createElement('section'); form.className = 'atom-test socratic-test';
  const heading = document.createElement('h3');
  heading.textContent = `Socratic learning Â· Question ${test.question_index + 1} of ${test.question_count}`;
  form.append(heading);
  const intro = document.createElement('p'); intro.className = 'socratic-instructions';
  intro.textContent = 'Explain your thinking. Your tutor will ask a follow-up, then score your understanding.';
  form.append(intro);
  (test.dialogue || []).forEach((item, index) => {
    const block = document.createElement('div'); block.className = 'socratic-dialogue';
    block.append(
      socraticMessage(`Tutor Â· Question ${index + 1}`, item.question, 'tutor'),
      socraticMessage('You', item.answer, 'learner'),
      socraticMessage('Tutor Â· Follow-up', item.probe, 'tutor'),
      socraticMessage('You Â· Reflection', item.reflection, 'learner'),
    );
    form.append(block);
  });
  if (test.phase === 'probe') {
    form.append(socraticMessage('You Â· Your previous answer', test.current_answer, 'learner'));
    form.append(socraticMessage('Tutor Â· Feedback', test.feedback || 'Thanks for sharing your reasoning.', 'tutor'));
    form.append(socraticMessage('Tutor Â· Follow-up question', test.probe || 'What evidence supports your answer?', 'tutor follow-up'));
  } else {
    form.append(socraticMessage('Tutor Â· Question', test.question || 'Explain this idea in your own words.', 'tutor prompt'));
  }
  const input = document.createElement('textarea');
  input.rows = 4; input.maxLength = 3000; input.placeholder = 'Write your answerâ€¦';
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
  heading.textContent = `Chapter ${chapter.index + 1} Â· Unit ${index + 1} of ${chapter.units.length} Â· ${unit.status.replace('_', ' ')}`;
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
  dual.textContent = `Teaching units: ${progress.units_complete ?? 0}/${progress.units_total ?? chapter.units.length} completed Â· Learning atoms: ${progress.atoms_complete ?? 0}/${progress.atoms_total ?? roadmap.atoms.length} mastered`;
  card.append(dual);
  const list = document.createElement('div'); list.className = 'concept-list';
  const listTitle = document.createElement('h4'); listTitle.textContent = 'Concepts in this unit'; list.append(listTitle);
  const chips = document.createElement('div'); chips.className = 'atom-chips';
  for (const atomId of unit.atom_ids) {
    const item = roadmap.atoms.find(candidate => candidate.node_id === atomId);
    if (!item) continue;
    const chip = document.createElement('button'); chip.type = 'button';
    chip.className = `atom-chip${item.node_id === selectedAtomId ? ' selected' : ''}${item.status === 'complete' ? ' complete' : ''}`;
    const score = item.score != null ? ` Â· ${item.score}%` : '';
    chip.textContent = `${item.title} Â· ${item.status.replace('_', ' ')}${score}`;
    chip.disabled = courseBusy || item.locked;
    chip.addEventListener('click', () => {
      selectedAtomId = item.node_id; selectedUnitId = unit.unit_id;
      atomAnswers = []; atomResult = null; renderRoadmap(); renderCourse();
    });
    chips.append(chip);
  }
  list.append(chips); card.append(list);
  renderLesson(card, unit.lesson);
  const controls = document.createElement('div'); controls.className = 'course-controls';
  if (!unit.lesson) {
    controls.append(courseButton('Teach this unit', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title }), true));
  } else {
    controls.append(courseButton('Rework Â· explain again', () => courseAction('teach_unit', { unit_id: unit.unit_id, chapter: chapter.title, force: true })));
    if (!atom.test) {
      controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
      controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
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
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test Â· ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, qIndex) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${qIndex + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `atom-${qIndex}`; radio.value = letter; radio.checked = atomAnswers[qIndex] === letter;
        radio.addEventListener('change', () => { atomAnswers[qIndex] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.disabled = courseBusy || atomAnswers.filter(Boolean).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  appendNextAtomButton(card, atom);
  appendChapterQuiz(card, chapter);
  courseView.append(card);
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
    courseView.replaceChildren(loadingState('Starting your courseâ€¦'));
    return;
  }
  const knowledgeGraph = chat.courseMode === 'knowledge_graph' || roadmap?.mode === 'knowledge_graph';
  if (knowledgeGraph && !['no', 'complete'].includes(chat.initialKnowledgeChoice)) {
    renderAtomNavigator();
    if (showAtomList && roadmap?.atoms?.length) { courseView.hidden = true; return; }
    courseView.hidden = false;
    courseView.textContent = chat.initialKnowledgeChoice === 'yes'
      ? 'Complete the opening quiz to continue to the course.'
      : 'Waiting for your choice: â€œIâ€™m newâ€ or â€œI know some of it.â€';
    if (roadmapLoads.has(roadmapKey(chat))) courseView.append(loadingState('Preparing the atom list in the backgroundâ€¦'));
    return;
  }
  if (!roadmap) {
    atomNavigator.hidden = true; atomFullList.hidden = true;
    courseView.replaceChildren(loadingState('Loading the course atomsâ€¦'));
    return;
  }
  if (courseBusy) courseView.append(loadingState(activeCourseAction === 'socratic_reply' ? 'Your tutor is thinkingâ€¦' : 'Working on your courseâ€¦'));
  renderAtomNavigator();
  if (showAtomList) { courseView.hidden = true; return; }
  courseView.hidden = false;
  const linear = roadmap.mode === 'linear';
  const onboardingState = roadmap.onboarding || {};
  const chaptersMode = linear || onboardingState.status === 'complete';
  if (!chaptersMode) { renderOnboarding(); return; }
  const atom = roadmap.atoms.find(item => item.node_id === selectedAtomId);
  if (!atom) { courseView.textContent = 'No atoms are available in this graph.'; return; }
  const chapter = chaptersMode ? roadmap.chapters.find(item => item.title === atom.chapter) : null;
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null && chapter.unlocked) ensureChapterPlan(chapter);
  const adaptiveUnit = chapter && Array.isArray(chapter.units) && atom.unit_id
    ? chapter.units.find(unit => unit.unit_id === atom.unit_id) : null;
  if (adaptiveUnit) { renderUnitCourse(atom, chapter, adaptiveUnit); return; }
  const card = document.createElement('div'); card.className = 'course-card';
  const heading = document.createElement('div'); heading.className = 'quiz-progress';
  heading.textContent = chaptersMode && chapter
    ? `Chapter ${chapter.index + 1} Â· Atom ${chapter.atom_ids.indexOf(atom.node_id) + 1} of ${chapter.atom_ids.length} Â· ${atom.status.replace('_', ' ')}`
    : `Stages 2â€“3 Â· Atom ${roadmap.atoms.indexOf(atom) + 1} of ${roadmap.atoms.length} Â· ${atom.status.replace('_', ' ')}`;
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
  if (metadataValues.length) { metadata.textContent = metadataValues.join(' Â· '); card.append(metadata); }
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
    note.textContent = `Skipped ${skipped.length} atom${skipped.length === 1 ? '' : 's'} that do not serve your goals: ${titles}${skipped.length > 3 ? ', â€¦' : ''}`;
    card.append(note);
  }
  if (chapter?.why) {
    const why = document.createElement('p'); why.className = 'quiz-origin';
    why.textContent = chapter.why; card.append(why);
  }
  if (atom.locked) {
    const locked = document.createElement('p'); locked.className = 'course-error';
    locked.textContent = 'Finish the previous chapterâ€™s quiz to unlock this chapter.';
    card.append(locked); courseView.append(card); return;
  }
  if (atom.lesson) renderLesson(card, atom.lesson);
  const controls = document.createElement('div'); controls.className = 'course-controls';
  controls.append(courseButton(atom.lesson ? 'Rework Â· explain again' : 'Teach this atom', () => courseAction('teach'), true));
  if (chapter && roadmap.adaptive?.enabled && chapter.plan === null) {
    controls.append(courseButton('Build teaching plan', () => courseAction('teaching_plan', { chapter: chapter.title })));
  }
  if (atom.lesson && !atom.test) {
    controls.append(courseButton(atom.status === 'complete' ? 'Retake standard test' : 'Standard test', () => courseAction('atom_test')));
    controls.append(courseButton('Socratic test', () => courseAction('socratic_test')));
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
    const testHeading = document.createElement('h3'); testHeading.textContent = `Atom test Â· ${atom.test.questions.length} questions`; form.append(testHeading);
    atom.test.questions.forEach((q, index) => {
      const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
      if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
      for (const letter of 'ABCD') {
        const label = document.createElement('label'); label.className = 'quiz-option';
        const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `atom-${index}`; radio.value = letter; radio.checked = atomAnswers[index] === letter;
        radio.addEventListener('change', () => { atomAnswers[index] = letter; renderCourse(); });
        const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
      }
      form.append(block);
    });
    const submit = courseButton('Submit test', () => courseAction('atom_submit', { test_id: atom.test.id, answers: atomAnswers }), true);
    submit.disabled = courseBusy || atomAnswers.filter(Boolean).length !== atom.test.questions.length; form.append(submit);
    appendCourseActionError(form, ['atom_submit']); card.append(form);
  }
  renderAtomTestHistory(card, atom);
  if (chaptersMode && chapter) {
    if (chapter.quiz) {
      const quiz = document.createElement('div'); quiz.className = 'atom-test';
      const quizHeading = document.createElement('h3');
      quizHeading.textContent = `Chapter ${chapter.index + 1} quiz Â· ${chapter.quiz.questions.length} questions`;
      quiz.append(quizHeading);
      chapter.quiz.questions.forEach((q, index) => {
        const block = document.createElement('fieldset'); const legend = document.createElement('legend'); appendMarkdownInline(legend, `${index + 1}. ${q.question}`); block.append(legend);
        if (q.origin) { const origin = document.createElement('div'); origin.className = 'quiz-origin'; origin.textContent = q.origin === 'book' ? 'From the book' : 'Generated from the book text'; block.append(origin); }
        for (const letter of 'ABCD') {
          const label = document.createElement('label'); label.className = 'quiz-option';
          const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `chapter-${index}`; radio.value = letter; radio.checked = chapterAnswers[index] === letter;
          radio.addEventListener('change', () => { chapterAnswers[index] = letter; renderCourse(); });
          const text = document.createElement('span'); appendMarkdownInline(text, `${letter}. ${q.options[letter]}`); label.append(radio, text); block.append(label);
        }
        quiz.append(block);
      });
      const submit = courseButton('Submit chapter quiz', () => chapterAction('chapter_submit', chapter.title, { quiz_id: chapter.quiz.id, answers: chapterAnswers }), true);
      submit.disabled = courseBusy || chapterAnswers.filter(Boolean).length !== chapter.quiz.questions.length;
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
      chapterResult.review.forEach((item, index) => { const row = document.createElement('p'); row.textContent = `${index + 1}. Your answer: ${item.selected} Â· Correct: ${item.answer}. ${item.explanation}`; card.append(row); });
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

