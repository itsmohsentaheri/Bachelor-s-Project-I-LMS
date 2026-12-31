const QUESTION_HISTORY_LABELS = {
  quiz_generate: 'Opening quiz', quiz_submit: 'Opening quiz',
  final_quiz_generate: 'Final quiz', final_quiz_submit: 'Final quiz',
  atom_test: 'Practice test', atom_submit: 'Practice test',
  unit_test: 'Unit test', unit_submit: 'Unit test',
  chapter_quiz: 'Chapter quiz', chapter_submit: 'Chapter quiz',
  placement_start: 'Placement test', placement_submit: 'Placement test',
  placement_nodes_start: 'Placement test', placement_nodes_submit: 'Placement test',
  interactive_start: 'Interactive lesson', interactive_continue: 'Interactive lesson',
  interactive_answer: 'Interactive lesson', interactive_clarify: 'Interactive lesson',
  socratic_reply: 'Socratic test',
  onboarding_reply: 'Course setup', chat_question: 'Assistant chat',
};

function renderQuestionHistory(container, questions) {
  container.replaceChildren();
  if (!questions.length) {
    const empty = document.createElement('p'); empty.textContent = window.t('No recorded questions yet.');
    container.append(empty); return;
  }
  for (const item of questions) {
    const card = document.createElement('article'); card.className = 'question-history-item';
    const meta = document.createElement('p'); meta.className = 'question-history-meta';
    const date = new Date(item.created_at);
    const timestamp = Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat(window.uiLanguage === 'fa' ? 'fa-IR' : 'en-US',
      { dateStyle: 'medium', timeStyle: 'short' }).format(date);
    meta.textContent = [window.t(QUESTION_HISTORY_LABELS[item.action] || 'Question history'), item.chapter, timestamp].filter(Boolean).join(' · ');
    card.append(meta);
    const question = document.createElement('h3'); appendMarkdownInline(question, item.question || ''); card.append(question);
    const choice = value => {
      if (value == null || value === '') return '';
      const text = String(value);
      return item.options && typeof item.options === 'object' && item.options[text] ? `${text}. ${item.options[text]}` : text;
    };
    const detail = (label, value) => {
      const row = document.createElement('div');
      const heading = document.createElement('strong'); heading.textContent = `${window.t(label)}: `;
      const content = document.createElement('span'); appendMarkdownInline(content, value);
      row.append(heading, content); card.append(row);
    };
    detail('Your answer', choice(item.answer) || window.t('Not answered yet'));
    detail(item.question_type === 'explanatory' || item.action?.startsWith('interactive_') || item.action === 'socratic_reply'
      ? 'Expected answer' : 'Correct answer', choice(item.correct_answer) || window.t('Not available'));
    if (item.feedback) detail('Feedback', String(item.feedback));
    container.append(card);
  }
}

async function openQuestionHistory() {
  const chat = activeChat();
  const dialog = document.getElementById('question-history-dialog');
  const container = document.getElementById('question-history-content');
  if (!chat?.documentId || !dialog || !container) return;
  const chatId = chat.id, documentId = chat.documentId;
  container.textContent = window.t('Loading questions…');
  if (!dialog.open) dialog.showModal();
  try {
    const response = await fetch('/api/agent/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'question_history', chat_id: chatId, document_id: documentId }),
    });
    const body = await response.json();
    if (!response.ok || !Array.isArray(body.questions)) throw new Error(body.error || 'Request failed.');
    if (activeChat()?.id !== chatId || activeChat()?.documentId !== documentId || !dialog.open) return;
    renderQuestionHistory(container, body.questions);
  } catch (error) {
    if (activeChat()?.id === chatId && activeChat()?.documentId === documentId && dialog.open) {
      container.textContent = window.t('Could not load question history: {message}', { message: error.message });
    }
  }
}
