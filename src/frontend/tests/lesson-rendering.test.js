const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createFrontendDom, renderMarkdown } = require('./helpers');

test('question history displays answers, options and unanswered questions in Persian', () => {
  const { window, document } = createFrontendDom();
  window.eval(fs.readFileSync(path.join(__dirname, '../scripts/learning/question-history.js'), 'utf8'));
  window.setUILanguage('fa');
  const container = document.createElement('div');
  window.renderQuestionHistory(container, [
    { action: 'unit_submit', chapter: 'فصل اول', question: 'کدام گزینه؟', question_type: 'multiple_choice',
      options: { A: 'اول', B: 'دوم' }, answer: 'A', correct_answer: 'B', feedback: 'توضیح' },
    { action: 'interactive_start', question: 'چرا؟', answer: null, correct_answer: null },
  ]);
  const cards = container.querySelectorAll('article');
  assert.match(cards[0].textContent, /پاسخ شما: A\. اول/);
  assert.match(cards[0].textContent, /پاسخ درست: B\. دوم/);
  assert.match(cards[0].textContent, /بازخورد: توضیح/);
  assert.match(cards[1].textContent, /هنوز پاسخ داده نشده است/);
  assert.match(cards[1].textContent, /پاسخ مورد انتظار: در دسترس نیست/);
});

test('question history opens in a dialog outside the course chat', async () => {
  const { window, document } = createFrontendDom();
  const page = new window.DOMParser().parseFromString(fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8'), 'text/html');
  const dialog = page.getElementById('question-history-dialog');
  assert.equal(dialog.closest('#course-message-content, #agent-messages'), null);
  document.body.append(document.importNode(dialog, true));
  const popup = document.getElementById('question-history-dialog');
  popup.showModal = () => { popup.open = true; };
  Object.assign(window, { activeChat: () => ({ id: 'chat', documentId: 'doc' }),
    fetch: async () => ({ ok: true, json: async () => ({ questions: [{ question: 'Why?', answer: 'Because' }] }) }) });
  window.eval(fs.readFileSync(path.join(__dirname, '../scripts/learning/question-history.js'), 'utf8'));
  await window.openQuestionHistory();
  assert.equal(popup.open, true);
  assert.match(popup.textContent, /Why\?/);
});

test('full list opens in a dialog without replacing the lesson and closes on selection', () => {
  const { window, document } = createFrontendDom();
  const page = new window.DOMParser().parseFromString(fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8'), 'text/html');
  const dialog = page.getElementById('atom-full-list-dialog');
  assert.equal(dialog.closest('#course-message-content, #agent-messages'), null);
  document.body.insertAdjacentHTML('beforeend', '<div id="atom-navigator"><strong id="atom-navigator-title"></strong><button id="full-atom-list">Full list</button><div id="atom-strip"></div></div><div id="agent-messages">Existing lesson</div>');
  document.body.append(document.importNode(dialog, true));
  const popup = document.getElementById('atom-full-list-dialog');
  popup.showModal = () => { popup.open = true; };
  popup.close = () => { popup.open = false; popup.dispatchEvent(new window.Event('close')); };
  const chat = { documentId: 'doc' };
  const atoms = [{ node_id: 'a1', title: 'First', status: 'not_started' }, { node_id: 'a2', title: 'Second', status: 'not_started' }];
  Object.assign(window, { activeChat: () => chat, roadmap: { mode: 'linear', atoms }, selectedAtomId: 'a1', selectedUnitId: null,
    atomNavigator: document.getElementById('atom-navigator'), atomStrip: document.getElementById('atom-strip'),
    atomFullList: document.getElementById('atom-full-list'), showAtomList: false, courseBusy: false,
    saveWorkspace: () => {}, renderRoadmap: () => {}, renderCourse: () => {}, errorNotification: () => {} });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/learning/course-navigation.js'), 'utf8');
  window.eval(source.slice(0, source.indexOf("document.getElementById('knowledge-yes')")));
  window.renderAtomNavigator();
  document.getElementById('full-atom-list').click();
  assert.equal(popup.open, true);
  assert.equal(document.getElementById('agent-messages').textContent, 'Existing lesson');
  assert.equal(document.getElementById('atom-strip').hidden, false);
  const cards = popup.querySelectorAll('.atom-list-card');
  assert.equal(cards.length, 2);
  cards[1].querySelector('.open-atom').click();
  assert.equal(popup.open, false);
  assert.equal(window.selectedAtomId, 'a2');
  assert.equal(document.getElementById('agent-messages').textContent, 'Existing lesson');
});

test('chat starts the selected unit test through the existing course action', async () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<form id="agent-form"></form><textarea id="agent-input"></textarea><button id="agent-send"></button>');
  const chat = { id: 'chat-12345', documentId: 'doc', title: 'Course', messages: [
    { role: 'assistant', kind: 'course_lesson', content: 'درس'.repeat(100000), lesson: { content: 'درس'.repeat(100000) } },
  ] };
  const actions = [];
  let sent;
  let resolveAction;
  const actionCalled = new Promise(resolve => { resolveAction = resolve; });
  Object.assign(window, {
    agentForm: document.getElementById('agent-form'), agentInput: document.getElementById('agent-input'),
    agentSend: document.getElementById('agent-send'), activeChat: () => chat, activeChatId: chat.id,
    selectedAtomId: 'a1', selectedUnitId: 'u1', roadmap: { atoms: [{ node_id: 'a1', unit_id: 'u1' }] },
    pendingChats: new Set(), courseBusy: false, saveWorkspace: () => {}, renderChats: () => {},
    renderAgentMessages: () => {}, loadAgentHistory: () => {}, errorNotification: () => {},
    courseAction: async (action, args) => { actions.push([action, args.unit_id]); resolveAction(); },
    fetch: async (url, options) => { sent = JSON.parse(options.body); return { ok: true, json: async () => ({ reply: 'Let’s start.', course_action: { action: 'unit_test', unit_id: 'u1', node_id: 'a1' } }) }; },
  });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/shell/app-events.js'), 'utf8');
  window.eval(source.slice(source.indexOf("agentForm.addEventListener('submit'"), source.indexOf("agentInput.addEventListener('keydown'")));
  window.agentInput.value = 'I understand; start the unit test.';
  window.agentForm.dispatchEvent(new window.Event('submit', { cancelable: true }));
  await actionCalled;
  assert.deepEqual(actions, [['unit_test', 'u1']]);
  assert.equal(chat.messages[2].content, 'Let’s start.');
  assert.equal(sent.messages.length, 1);
  assert.equal(sent.messages[0].content, 'I understand; start the unit test.');
});

test('large legacy history is imported in bounded batches without lesson payloads', async () => {
  const { window } = createFrontendDom();
  const original = Array.from({ length: 15 }, (_, index) => ({ role: 'user', content: `${index} ${'آ'.repeat(5997)}` }));
  const chat = { id: 'chat-12345', documentId: 'doc', messages: [
    { role: 'assistant', kind: 'course_lesson', content: 'درس'.repeat(100000), lesson: { content: 'درس'.repeat(100000) } }, ...original,
  ] };
  const requests = [];
  Object.assign(window, { activeChatId: chat.id, pendingChats: new Set(), saveWorkspace: () => {}, renderChats: () => {}, renderAgentMessages: () => {}, errorNotification: () => {},
    fetch: async (url, options) => {
      assert.ok(Buffer.byteLength(options.body) < 128 * 1024);
      const payload = JSON.parse(options.body); requests.push(payload);
      return { ok: true, json: async () => ({ messages: payload.legacy_final ? original : [], importing: !payload.legacy_final }) };
    } });
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('const agentHistoryLoads'), source.indexOf('function renderChats()')));
  assert.equal(await window.loadAgentHistory(chat), true);
  assert.ok(requests.length > 1);
  assert.deepEqual(requests.flatMap(request => request.messages).map(message => message.content), original.map(message => message.content));
  assert.equal(chat.messages.length, original.length);
});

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

test('unit introduction stays before the lesson and later chat when its indexed message is hidden', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message user" data-chat-message-index="0">Earlier exchange</div><div class="agent-message user" data-chat-message-index="2">Question</div><div class="agent-message assistant" data-chat-message-index="3">Answer</div></div>');
  const messages = document.getElementById('agent-messages');
  const introduction = document.createElement('div');
  introduction.textContent = 'Unit introduction';
  window.placeLessonMessage(messages, introduction, { lessonMessageOffset: 1 });
  assert.deepEqual([...messages.children].map(message => message.textContent), ['Earlier exchange', 'Unit introduction', 'Question', 'Answer']);
});

test('sending chat preserves the introduction before the active lesson', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">Unit introduction</div><div class="agent-message assistant agent-course-followup"><div class="course-lesson-followup" data-unit-id="u1" data-lesson-mode="standard">Lesson</div></div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', lessonMessageOffset: 1, lessonContentPosition: { unitId: 'u1', offset: 1 }, messages: [
    { role: 'user', content: 'Earlier exchange' },
    { role: 'assistant', kind: 'course_lesson', unit_id: 'u1', lesson_mode: 'standard', lesson: {}, content: 'Lesson' },
    { role: 'user', content: 'Explain this' },
  ] };
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'),
    pendingChats: new Set(), roadmap: { chapters: [] }, renderLearningStart: () => {} });
  window.renderAgentMessages();
  chat.messages.push({ role: 'assistant', content: 'Explanation' });
  window.renderAgentMessages();
  assert.deepEqual([...window.agentMessages.children].map(message => message.textContent.trim()),
    ['Earlier exchange', 'Unit introduction', 'Lesson', 'Explain this', 'Explanation']);
});

test('continued interactive sections follow earlier exchanges in saved order', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">Introduction</div><div class="agent-message assistant agent-course-followup"><div class="course-lesson-followup" data-unit-id="u1" data-lesson-mode="interactive" data-session-id="s1" data-section-index="1">Second section</div></div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', lessonMessageOffset: 0, lessonContentPosition: { unitId: 'u1', offset: 0 }, messages: [
    { role: 'assistant', kind: 'course_lesson', unit_id: 'u1', lesson_mode: 'interactive', session_id: 's1', section_index: 0, lesson: { content: 'First section' } },
    { role: 'assistant', content: 'Question' },
    { role: 'user', content: 'Answer' },
    { role: 'assistant', kind: 'course_lesson', unit_id: 'u1', lesson_mode: 'interactive', session_id: 's1', section_index: 1, lesson: { content: 'Second section' } },
    { role: 'user', content: 'Follow-up question' },
  ] };
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'),
    pendingChats: new Set(), renderLearningStart: () => {}, renderSavedCourseLesson: (element, message) => { element.textContent = message.lesson.content; } });
  window.renderAgentMessages();
  window.renderAgentMessages();
  assert.deepEqual([...window.agentMessages.children].map(message => message.textContent.trim()),
    ['Introduction', 'First section', 'Question', 'Answer', 'Second section', 'Follow-up question']);
});

test('continuing anchors a new section after existing messages only on success', async () => {
  const { window } = createFrontendDom();
  const source = fs.readFileSync(path.join(__dirname, '../scripts/learning/course-api.js'), 'utf8');
  window.eval(source.slice(source.indexOf('async function courseAction('), source.indexOf('async function chapterAction(')));
  const chat = { id: 'chat', documentId: 'doc', lessonContentPosition: { unitId: 'u1', offset: 0 }, messages: [{}, {}, {}] };
  const session = { session_id: 's1', section_index: 0, section: { content: 'First section' } };
  let fail = false;
  Object.assign(window, { activeChat: () => chat, selectedAtomId: 'a1', roadmap: { chapters: [{ units: [{ unit_id: 'u1', interactive: session }] }] },
    selectedTeachingLanguage: () => 'en', renderCourse: () => {}, saveWorkspace: () => {}, renderRoadmap: () => {}, errorNotification: () => {},
    prepareInteractiveSubmission: async () => ({ action: 'interactive_continue', submission_id: 'submission' }),
    interactivePendingKey: () => 'pending',
    roadmapRequest: async () => {
      assert.equal(chat.lessonContentPosition.offset, 0);
      if (fail) throw new Error('Request failed');
      return { chapters: [{ units: [{ unit_id: 'u1', interactive: { ...session, section_index: 1, section: { content: 'Second section' } } }] }] };
    },
    rememberRoadmap: (current, result) => { window.roadmap = result; },
    loadAgentHistory: async () => { chat.messages.push({}); },
  });
  fail = true;
  await window.courseAction('interactive_continue', { unit_id: 'u1' });
  assert.equal(chat.lessonContentPosition.offset, 0);
  fail = false;
  await window.courseAction('interactive_continue', { unit_id: 'u1' });
  assert.equal(chat.lessonContentPosition.offset, 3);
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

test('interactive questions appear after chat in separate messages and keep their controls', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"><div class="agent-message user">Earlier question</div><div class="agent-message assistant">Earlier answer</div></div></section></div>');
  document.getElementById('course-message-content').append(document.getElementById('course-view'));
  const atom = { node_id: 'a1', title: 'Graphs', status: 'not_started' };
  const unit = { unit_id: 'u1', title: 'Graph basics', status: 'not_started', teaching_depth: 'standard', estimated_minutes: 8, atom_ids: ['a1'],
    interactive: { language: 'en', status: 'waiting_for_answer', session_id: 's', section_index: 0, section_count: 1,
      section: { title: 'Lesson', content: 'Lesson explanation', atom_ids: ['a1'] }, feedback: 'Earlier feedback', question: 'What is an edge?' } };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  let submitted;
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' },
    courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], progress: {} }, selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    pendingInteractiveSubmission: () => null, courseAction: (action, data) => { submitted = { action, data }; },
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.onclick = action; return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.renderUnitCourse(atom, chapter, unit);
  window.syncLessonConversation();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.doesNotMatch(messages[0].textContent, /Lesson explanation/);
  assert.match(messages[2].textContent, /Earlier answer/);
  assert.match(messages[3].textContent, /Lesson explanation/);
  assert.match(messages[4].textContent, /Earlier feedback/);
  assert.match(messages[5].textContent, /What is an edge/);
  assert.doesNotMatch(messages[0].textContent, /What is an edge/);
  messages[5].querySelector('textarea').value = 'A connection';
  [...messages[5].querySelectorAll('button')].find(button => button.textContent === 'Submit answer').click();
  assert.equal(submitted.action, 'interactive_answer');
  assert.equal(submitted.data.answer, 'A connection');
  window.lmsShell.getView = () => 'chat';
  window.syncLessonConversation();
  assert.equal(document.querySelector('#agent-messages .agent-course-followup'), null);
  assert.match(document.getElementById('course-message-content').textContent, /What is an edge/);
});

test('submitted interactive exchange remains before feedback and the next question', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">Introduction</div><div class="agent-message assistant agent-course-followup"><div>Feedback</div></div><div class="agent-message assistant agent-course-followup"><div>Next question</div></div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'assistant', kind: 'interactive_question', content: 'Why is this true?' },
    { role: 'user', kind: 'interactive_answer', content: 'Because of the evidence.' },
  ] };
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'),
    pendingChats: new Set(), roadmap: { chapters: [] }, renderLearningStart: () => {} });
  window.renderAgentMessages();
  window.renderAgentMessages();
  assert.deepEqual([...window.agentMessages.children].map(message => message.textContent.trim()),
    ['Introduction', 'Why is this true?', 'Because of the evidence.', 'Feedback', 'Next question']);
});

test('continue is attached to feedback and the feedback remains after advancing', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"></div></section></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  document.getElementById('course-message-content').append(document.getElementById('course-view'));
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const atom = { node_id: 'a1', title: 'Graphs', status: 'not_started' };
  const interactive = { language: 'en', status: 'ready_to_continue', session_id: 's1', section_index: 0, section_count: 2,
    section: { title: 'First', content: 'First section', atom_ids: ['a1'] }, feedback: 'Correct!' };
  const unit = { unit_id: 'u1', title: 'Graphs', status: 'not_started', teaching_depth: 'standard', estimated_minutes: 5, atom_ids: ['a1'], interactive };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  const chat = { id: 'chat', documentId: 'doc', lessonContentPosition: { unitId: 'u1', offset: 0 }, messages: [
    { role: 'assistant', kind: 'interactive_question', content: 'Why?' },
    { role: 'user', kind: 'interactive_answer', content: 'Because' },
    { role: 'assistant', kind: 'interactive_feedback', unit_id: 'u1', session_id: 's1', section_index: 0, content: 'Correct!' },
  ] };
  let action;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    lmsShell: { getView: () => 'course' }, courseView: document.getElementById('course-view'),
    roadmap: { atoms: [atom], chapters: [chapter], progress: {} }, selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    pendingInteractiveSubmission: () => null, courseAction: value => { action = value; }, renderLearningStart: () => {},
    courseButton: (label, callback) => { const button = document.createElement('button'); button.textContent = label; button.onclick = callback; return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {},
    renderCourseContent: () => { window.courseView.replaceChildren(); window.renderUnitCourse(atom, chapter, unit); } });
  window.renderCourse();
  const feedback = [...window.agentMessages.children].find(message => message.textContent.includes('Correct!'));
  assert.equal((window.agentMessages.textContent.match(/Correct!/g) || []).length, 1);
  feedback.querySelector('button').click();
  assert.equal(action, 'interactive_continue');
  Object.assign(interactive, { status: 'waiting_for_answer', section_index: 1, feedback: '', question: 'Next question?',
    section: { title: 'Second', content: 'Second section', atom_ids: ['a1'] } });
  chat.messages.push({ role: 'assistant', kind: 'course_lesson', unit_id: 'u1', lesson_mode: 'interactive', session_id: 's1', section_index: 1,
    lesson: { teaching_language: 'en', sections: [interactive.section] } });
  window.renderCourse();
  window.renderCourse();
  const messages = [...window.agentMessages.children];
  const savedFeedback = messages.find(message => message.textContent.includes('Correct!'));
  assert.ok(savedFeedback);
  assert.equal(savedFeedback.querySelector('button'), null);
  assert.equal((window.agentMessages.textContent.match(/Correct!/g) || []).length, 1);
  assert.ok(messages.indexOf(savedFeedback) < messages.findIndex(message => message.textContent.includes('Second section')));
});

test('teaching adds a separate lesson message after the introduction', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"><div class="agent-message user" data-chat-message-index="0">Earlier chat</div><div class="agent-message user" data-chat-message-index="1">Later chat</div></div></section></div>');
  document.getElementById('course-message-content').append(document.getElementById('course-view'));
  const chat = { documentId: 'doc', lessonContentPosition: { unitId: 'u1', offset: 1 } };
  const atom = { node_id: 'a1', title: 'Graphs', objective: 'Explain edges', status: 'not_started' };
  const unit = { unit_id: 'u1', title: 'Graphs', status: 'not_started', teaching_depth: 'standard', estimated_minutes: 5, atom_ids: ['a1'],
    learning_objectives: ['Explain edges'], lesson: { teaching_language: 'en', sections: [{ title: 'Lesson', content: 'Edges connect nodes', atom_ids: ['a1'] }] } };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  const actions = [];
  Object.assign(window, { activeChat: () => chat, lmsShell: { getView: () => 'course' },
    courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], progress: {} }, selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    courseAction: action => actions.push(action),
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.onclick = action; return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.renderUnitCourse(atom, chapter, unit);
  window.syncLessonConversation();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.match(messages[0].textContent, /Next unit: Graphs/);
  assert.match(messages[0].textContent, /Learning objective: Explain edges/);
  assert.doesNotMatch(messages[0].textContent, /Edges connect nodes/);
  assert.equal(messages[1].textContent, 'Earlier chat');
  assert.match(messages[2].textContent, /Edges connect nodes/);
  assert.match(messages[2].textContent, /Unit test/);
  assert.match(messages[2].textContent, /Score at least 70%/);
  for (const label of ['Start interactive lesson', 'Rework · explain again', 'Practice questions', 'Start unit test']) {
    const button = [...messages[2].querySelectorAll('button')].find(item => item.textContent === label);
    assert.ok(button, `${label} belongs to the lesson message`);
    button.click();
  }
  assert.deepEqual(actions, ['interactive_start', 'teach_unit', 'atom_test', 'unit_test']);
  assert.equal(messages[3].textContent, 'Later chat');
});

test('earlier lesson content remains in chat when selecting another unit', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"></div></section></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', lessonContentPosition: { unitId: 'u1', offset: 0 }, messages: [
    { role: 'assistant', kind: 'course_lesson', unit_id: 'u1', lesson_mode: 'standard', content: 'First explanation', lesson: { sections: [{ title: 'First', content: 'First explanation' }] } },
    { role: 'user', content: 'A question about the first unit' },
    { role: 'assistant', kind: 'course_lesson', unit_id: 'u2', lesson_mode: 'standard', content: 'Second explanation', lesson: { sections: [{ title: 'Second', content: 'Second explanation' }] } },
  ] };
  let unitId = 'u1';
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [] }, lmsShell: { getView: () => 'course' }, renderLearningStart: () => {},
    renderCourseContent: () => {
      const content = document.getElementById('course-message-content');
      content.replaceChildren();
      const lesson = document.createElement('div'); lesson.className = 'course-chat-followup course-lesson-followup';
      lesson.dataset.unitId = unitId; lesson.dataset.lessonMode = 'standard';
      lesson.textContent = unitId === 'u1' ? 'First explanation' : 'Second explanation';
      content.append(lesson);
    } });
  window.renderCourse();
  assert.equal((document.getElementById('agent-messages').textContent.match(/First explanation/g) || []).length, 1);
  unitId = 'u2';
  chat.lessonMessageOffset = 2;
  chat.lessonContentPosition = { unitId: 'u2', offset: 2 };
  window.renderCourse();
  window.renderCourse();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.match(messages[0].textContent, /First explanation/);
  assert.match(messages[1].textContent, /question about the first unit/);
  assert.match(messages.at(-1).textContent, /Second explanation/);
  assert.equal((document.getElementById('agent-messages').textContent.match(/Second explanation/g) || []).length, 1);
});

test('saved lesson keeps the original layout, controls, and unit test', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'a1', title: 'Graphs', status: 'taught', related_resources: [
    { title: 'Reference', url: 'https://example.com/reference' },
  ] };
  const lesson = { teaching_language: 'en', sections: [{ title: 'Edges', content: 'Edges connect nodes.', atom_ids: ['a1'] }] };
  const unit = { unit_id: 'u1', title: 'Graphs', status: 'not_started', teaching_depth: 'standard', estimated_minutes: 5,
    atom_ids: ['a1'], learning_objectives: ['Explain edges'], lesson };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  const calls = [];
  Object.assign(window, { courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], chapters: [chapter], progress: {} },
    selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    courseAction: (action, data) => calls.push({ action, data }),
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.onclick = action; return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.renderUnitCourse(atom, chapter, unit);
  const original = document.querySelector('.course-lesson-followup');
  const saved = document.createElement('div');
  window.renderSavedCourseLesson(saved, { lesson, atoms: [atom], unit_id: 'u1', node_id: 'a1', lesson_mode: 'standard', lesson_scope: 'unit' });
  assert.equal(saved.innerHTML, original.innerHTML);
  window.selectedAtomId = 'a2';
  window.selectAtom = nodeId => { window.selectedAtomId = nodeId; };
  [...saved.querySelectorAll('button')].find(button => button.textContent === 'Practice questions').click();
  assert.equal(calls[0].action, 'atom_test');
  assert.equal(window.selectedAtomId, 'a1');
  const interactive = document.createElement('div');
  window.renderSavedCourseLesson(interactive, { lesson, atoms: [atom], unit_id: 'u1', node_id: 'a1',
    lesson_mode: 'interactive', lesson_scope: 'unit', section_index: 1, section_count: 3 });
  assert.match(interactive.textContent, /Lesson progress: 2\/3/);
});

test('chapter completion notice appears after existing chat with its quiz action', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"><section id="chapter-card">Lesson introduction<div class="course-chat-followup">Lesson content</div></section></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"><div class="agent-message user">Earlier question</div><div class="agent-message assistant">Earlier answer</div></div></section></div>');
  let action;
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' }, chapterResult: null,
    chapterAction: (name, title) => { action = { name, title }; },
    courseButton: (label, callback) => { const button = document.createElement('button'); button.textContent = label; button.onclick = callback; return button; } });
  window.appendChapterQuiz(document.getElementById('chapter-card'), { index: 0, title: 'Graphs', complete: true });
  window.syncLessonConversation();
  window.syncLessonConversation();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.doesNotMatch(messages[0].textContent, /Chapter 1 complete/);
  assert.match(messages.at(-2).textContent, /Lesson content/);
  assert.match(messages.at(-1).textContent, /Chapter 1 complete\. Pass the chapter quiz/);
  messages.at(-1).querySelector('button').click();
  assert.deepEqual(action, { name: 'chapter_quiz', title: 'Graphs' });
});

test('separate assessment messages enable submission as answers are entered', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"><div class="atom-test"><fieldset class="course-chat-followup"></fieldset><button class="course-chat-followup" type="button" disabled>Submit</button></div></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"><div class="agent-message user">Earlier chat</div></div></section></div>');
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' }, courseBusy: false });
  const answers = [''];
  window.renderAssessmentQuestion(document.querySelector('fieldset'), { type: 'explanatory', question: 'Explain graphs' }, 0, 'unit', answers);
  window.syncLessonConversation();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.match(messages.at(-2).textContent, /Explain graphs/);
  const input = messages.at(-2).querySelector('textarea');
  input.value = 'Nodes and edges';
  input.dispatchEvent(new window.Event('input'));
  assert.equal(messages.at(-1).querySelector('button').disabled, false);
  assert.equal(answers[0], 'Nodes and edges');
});

test('chat messages retain rich content and assessment styling', () => {
  const { window, document } = createFrontendDom();
  for (const file of ['learning.css', 'chat.css']) {
    const style = document.createElement('style');
    style.textContent = fs.readFileSync(path.join(__dirname, '../styles', file), 'utf8');
    document.head.append(style);
  }
  document.body.insertAdjacentHTML('beforeend', '<div id="course-chat-slot"><div id="agent-messages"></div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'assistant', content: 'جدول توضیح\n\n| نام | مقدار |\n| --- | --- |\n| سرعت | $v$ |\n\n```\nx = 1\n```' },
    { role: 'assistant', content: 'آزمون', kind: 'unit_test_question', assessment_id: 1, question_index: 0, selected: 'A',
      question: { question: 'کدام گزینه درست است؟', type: 'multiple_choice', options: { A: 'گزینه اول', B: 'گزینه دوم', C: 'گزینه سوم', D: 'گزینه چهارم' } } },
    { role: 'user', content: 'پرسش من' },
  ] };
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [] }, renderLearningStart: () => {} });
  window.renderAgentMessages();
  const messages = [...document.querySelector('#agent-messages').children];
  const table = messages[0].querySelector('table');
  assert.equal(table.parentElement.className, 'table-scroll');
  assert.equal(window.getComputedStyle(table.parentElement).overflowX, 'auto');
  assert.equal(window.getComputedStyle(table).borderCollapse, 'collapse');
  assert.equal(messages[0].querySelector('pre').dir, 'ltr');
  assert.equal(messages[0].querySelector('.math-inline').dir, 'ltr');
  const fieldset = messages[1].querySelector('fieldset');
  assert.equal(window.getComputedStyle(fieldset).display, 'grid');
  assert.equal(fieldset.disabled, true);
  assert.equal(fieldset.querySelector('input[value="A"]').checked, true);
  assert.equal(messages[2].querySelector('div').dir, 'rtl');
});

test('passed test result keeps its next lesson action in the chat', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">First lesson</div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat-12345', documentId: 'doc', messages: [
    { role: 'assistant', content: 'What is an edge?', kind: 'unit_test_question', assessment_id: 1, question_index: 0, selected: 'A',
      question: { question: 'What is an edge?', type: 'multiple_choice', options: { A: 'A connection', B: 'A node', C: 'A tree', D: 'A graph' } } },
    { role: 'assistant', content: 'You passed the test. Score: 100%.', kind: 'unit_test_result', passed: true, unit_id: 'u1', node_id: 'a1' },
  ] };
  let selected;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [{ units: [{ unit_id: 'u1', atom_ids: ['a1'] }] }], atoms: [
      { node_id: 'a1', status: 'complete' }, { node_id: 'a2', status: 'not_started', locked: false }] },
    selectAtom: id => { selected = id; document.querySelector('.agent-lesson-message').textContent = 'Next lesson'; },
    renderLearningStart: () => {}, lmsShell: { setView: () => {} } });
  window.renderAgentMessages();
  assert.match(document.getElementById('agent-messages').textContent, /What is an edge/);
  assert.match(document.getElementById('agent-messages').textContent, /You passed the test/);
  const fieldset = document.querySelector('.agent-assessment-question fieldset');
  assert.equal(fieldset.disabled, true);
  assert.equal(fieldset.querySelector('input[value="A"]').checked, true);
  assert.equal(fieldset.querySelectorAll('.quiz-option').length, 4);
  assert.equal(document.querySelectorAll('#agent-messages .agent-message.user').length, 0);
  document.querySelector('.chat-next-lesson').click();
  assert.equal(selected, 'a2');
  assert.equal(document.querySelector('#agent-messages').lastElementChild.textContent, 'Next lesson');
  chat.messages.push({ role: 'user', content: 'A follow-up question' });
  window.renderAgentMessages();
  const messages = [...document.querySelector('#agent-messages').children];
  assert.match(messages.at(-3).textContent, /You passed the test/);
  assert.equal(messages.at(-2).textContent, 'Next lesson');
  assert.equal(messages.at(-1).textContent, 'A follow-up question');
  chat.messages[1].passed = false;
  window.renderAgentMessages();
  assert.equal(document.querySelector('.chat-next-lesson'), null);
  chat.messages[0].question = { question: 'Explain an edge', type: 'explanatory' };
  chat.messages[0].selected = 'A connection between nodes';
  window.renderAgentMessages();
  const response = document.querySelector('.agent-assessment-question textarea');
  assert.equal(response.value, 'A connection between nodes');
  assert.equal(response.closest('fieldset').disabled, true);
});

test('interactive completion offers the next unit and stays in chat', () => {
  const { window, document } = createFrontendDom();
  for (const file of ['base.css', 'chat.css']) {
    const style = document.createElement('style');
    style.textContent = fs.readFileSync(path.join(__dirname, '../styles', file), 'utf8');
    document.head.append(style);
  }
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">Interactive lesson</div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'user', content: 'My answer' },
    { role: 'assistant', kind: 'interactive_unit_result', passed: true, unit_id: 'u1', node_id: 'a1', session_id: 's1',
      content: 'You completed the interactive lesson and passed this unit.' },
  ] };
  let selected;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [{ units: [{ unit_id: 'u1', atom_ids: ['a1'] }, { unit_id: 'u2', atom_ids: ['a2'] }] }],
      atoms: [{ node_id: 'a1', status: 'complete' }, { node_id: 'a2', status: 'not_started', locked: false }] },
    selectAtom: id => { selected = id; document.querySelector('.agent-lesson-message').textContent = 'Next unit'; },
    renderLearningStart: () => {}, lmsShell: { setView: () => {} } });
  window.renderAgentMessages();
  const result = document.querySelector('[data-chat-message-index="1"]');
  assert.match(result.textContent, /passed this unit/);
  const button = result.querySelector('.chat-next-lesson');
  assert.ok(button.classList.contains('btn') && button.classList.contains('primary'));
  assert.equal(window.getComputedStyle(button).display, 'inline-flex');
  assert.equal(window.getComputedStyle(button).whiteSpace, 'normal');
  assert.equal(window.getComputedStyle(button).minHeight, '40px');
  button.click();
  assert.equal(selected, 'a2');
  assert.equal(document.querySelector('#agent-messages').lastElementChild.textContent, 'Next unit');
  window.renderAgentMessages();
  assert.match(document.querySelector('[data-chat-message-index="1"]').textContent, /passed this unit/);
});

test('final interactive unit completion offers the chapter quiz', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button><div id="chapter-card"></div>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'assistant', kind: 'interactive_unit_result', passed: true, unit_id: 'u1', node_id: 'a1', content: 'Unit complete' },
  ] };
  const chapter = { index: 0, title: 'Graphs', complete: true, units: [{ unit_id: 'u1', atom_ids: ['a1'] }] };
  let action;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [chapter], atoms: [{ node_id: 'a1', status: 'complete' }] }, selectedAtomId: 'a1', courseBusy: false,
    chapterResult: null, renderLearningStart: () => {}, lmsShell: { setView: () => {} },
    chapterAction: (name, title) => { action = { name, title }; },
    courseButton: (label, callback) => { const button = document.createElement('button'); button.textContent = label; button.onclick = callback; return button; } });
  window.renderAgentMessages();
  document.querySelector('.chat-chapter-quiz').click();
  assert.deepEqual(action, { name: 'chapter_quiz', title: 'Graphs' });
  window.appendChapterQuiz(document.getElementById('chapter-card'), chapter);
  assert.equal(document.querySelector('#chapter-card button'), null);
});

test('chapter quiz action stays with the final passed unit result', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button><div id="chapter-card"></div>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'assistant', content: 'First unit passed', kind: 'unit_test_result', passed: true, unit_id: 'u1' },
    { role: 'assistant', content: 'Final unit passed', kind: 'unit_test_result', passed: true, unit_id: 'u2' },
    { role: 'user', content: 'A later question' },
  ] };
  const chapter = { index: 0, title: 'Graphs', complete: true, atom_ids: ['a1', 'a2'], units: [
    { unit_id: 'u1', atom_ids: ['a1'] }, { unit_id: 'u2', atom_ids: ['a2'] },
  ] };
  let action;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [chapter], atoms: [{ node_id: 'a2' }] }, selectedAtomId: 'a1', courseBusy: false, chapterResult: null, renderLearningStart: () => {},
    selectAtom: id => { window.selectedAtomId = id; },
    chapterAction: (name, title) => { action = { name, title }; },
    courseButton: (label, callback) => { const button = document.createElement('button'); button.textContent = label; button.onclick = callback; return button; } });
  window.renderAgentMessages();
  const result = document.querySelector('[data-chat-message-index="1"]');
  assert.match(result.textContent, /Final unit passed/);
  result.querySelector('.chat-chapter-quiz').click();
  assert.deepEqual(action, { name: 'chapter_quiz', title: 'Graphs' });
  assert.equal(window.selectedAtomId, 'a2');
  assert.equal(document.querySelector('[data-chat-message-index="0"] .chat-chapter-quiz'), null);
  window.appendChapterQuiz(document.getElementById('chapter-card'), chapter);
  assert.equal(document.querySelector('#chapter-card button'), null);
  chapter.quiz = { questions: [] };
  window.renderAgentMessages();
  assert.equal(document.querySelector('[data-chat-message-index="1"] button'), null);
});

test('chapter mastery message starts the next chapter first unit in a new message', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="agent-messages"><div class="agent-message assistant agent-lesson-message">Previous lesson</div></div><select id="agent-document"></select><button id="agent-send"></button><button id="chat-clear"></button><div id="chapter-card"></div>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chat/conversations.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function renderAgentMessages()'), source.indexOf('function activateChat(')));
  const chat = { id: 'chat', documentId: 'doc', messages: [
    { role: 'assistant', kind: 'chapter_test_result', chapter_title: 'Graphs', content: 'You mastered this chapter.' },
  ] };
  const chapter = { index: 0, title: 'Graphs', quiz_complete: true };
  let selected;
  Object.assign(window, { activeChat: () => chat, agentMessages: document.getElementById('agent-messages'),
    agentDocument: document.getElementById('agent-document'), agentSend: document.getElementById('agent-send'), pendingChats: new Set(),
    roadmap: { chapters: [chapter, { title: 'Trees', unlocked: true, atom_ids: ['fallback'], units: [{ atom_ids: ['tree-1'] }] }] },
    chapterResult: null, renderLearningStart: () => {}, lmsShell: { setView: () => {} },
    selectAtom: id => { selected = id; document.querySelector('.agent-lesson-message').textContent = 'Next unit'; } });
  window.renderAgentMessages();
  const result = document.querySelector('[data-chat-message-index="0"]');
  assert.match(result.textContent, /mastered this chapter/);
  result.querySelector('.chat-next-chapter').click();
  assert.equal(selected, 'tree-1');
  assert.equal(document.querySelector('#agent-messages').lastElementChild.textContent, 'Next unit');
  window.appendChapterQuiz(document.getElementById('chapter-card'), chapter);
  assert.equal(document.querySelector('#chapter-card button'), null);
  chat.messages[0].chapter_title = 'Trees';
  window.renderAgentMessages();
  assert.equal(document.querySelector('.chat-next-chapter'), null);
});

test('Socratic dialogue uses separate tutor and learner messages', () => {
  const { window, document } = createFrontendDom();
  document.body.insertAdjacentHTML('beforeend', '<div id="course-message-placeholder" hidden></div><div id="course-message-content"><div id="socratic-card"></div></div><div id="course-chat-slot" hidden></div><div id="standalone-chat-slot"><section id="agent-conversation"><div id="agent-messages"></div></section></div>');
  const source = fs.readFileSync(path.join(__dirname, '../scripts/learning/course-navigation.js'), 'utf8');
  window.eval(source.slice(source.indexOf('function socraticMessage('), source.indexOf('function renderAtomTestHistory(')));
  Object.assign(window, { activeChat: () => ({ documentId: 'doc' }), lmsShell: { getView: () => 'course' }, courseBusy: false,
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.onclick = action; return button; },
    appendCourseActionError: () => {}, courseAction: () => {} });
  window.renderSocraticTest(document.getElementById('socratic-card'), { test: { phase: 'question', question_index: 0, question_count: 2,
    question: 'Next question?', dialogue: [{ question: 'First question?', answer: 'First answer', probe: 'Why?', reflection: 'Because.' }] } });
  window.syncLessonConversation();
  const bubbles = [...document.querySelectorAll('#agent-messages .agent-course-followup')];
  assert.equal(bubbles.length, 6);
  assert.match(bubbles[0].textContent, /First question/);
  assert.ok(bubbles[1].classList.contains('user'));
  assert.match(bubbles[1].textContent, /First answer/);
  assert.match(bubbles[4].textContent, /Next question/);
  assert.ok(bubbles[5].querySelector('textarea'));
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
  assert.doesNotMatch(document.getElementById('course-view').textContent, /Unit test|Start unit test/);
});

test('completed interactive sessions without recorded history can still advance', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'a1', title: 'First', status: 'complete' };
  const unit = { unit_id: 'u1', title: 'Unit', status: 'complete', teaching_depth: 'standard', estimated_minutes: 8,
    atom_ids: ['a1'], interactive: { status: 'completed', language: 'en', session_id: 'session', section_index: 0, section_count: 1 } };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  const chat = { messages: [{ role: 'user', content: 'Earlier' }] };
  let selected;
  Object.assign(window, { activeChat: () => chat, courseView: document.getElementById('course-view'),
    roadmap: { atoms: [atom, { node_id: 'a2', status: 'not_started', locked: false }], progress: {} },
    selectedAtomId: 'a1', courseBusy: false, chapterResult: null, selectAtom: id => { selected = id; },
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = label; button.onclick = action; return button; },
    pendingInteractiveSubmission: () => null, appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.renderUnitCourse(atom, chapter, unit);
  const button = [...document.querySelectorAll('button')].find(item => item.textContent === 'Proceed to the next lesson');
  assert.ok(button.classList.contains('btn') && button.classList.contains('chat-completion-action'));
  button.click();
  assert.equal(selected, 'a2');
  assert.equal(chat.lessonMessageOffset, 1);
  chat.messages.push({ kind: 'interactive_unit_result', unit_id: 'u1', session_id: 'session' });
  window.courseView.replaceChildren();
  window.renderUnitCourse(atom, chapter, unit);
  assert.doesNotMatch(window.courseView.textContent, /Interactive lesson complete/);
});

test('interactive units hide unit tests in current and previously saved lessons', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'a1', title: 'Graphs', status: 'taught' };
  const lesson = { teaching_language: 'en', sections: [{ title: 'Edges', content: 'Edges connect nodes.', atom_ids: ['a1'] }] };
  const unit = { unit_id: 'u1', title: 'Graphs', status: 'in_progress', teaching_depth: 'standard', estimated_minutes: 5,
    atom_ids: ['a1'], lesson, assessment: { id: 'old-test', questions: [{ question: 'Old question?' }] },
    interactive: { status: 'waiting_for_answer', language: 'en', session_id: 'session', section_index: 0, section_count: 1,
      section: lesson.sections[0], question: 'Interactive question?' } };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  Object.assign(window, { courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], chapters: [chapter], progress: {} },
    selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    courseButton: label => { const button = document.createElement('button'); button.textContent = label; return button; },
    pendingInteractiveSubmission: () => null, appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.renderUnitCourse(atom, chapter, unit);
  assert.doesNotMatch(window.courseView.textContent, /Unit test|Old question/);
  const saved = document.createElement('div');
  window.renderSavedCourseLesson(saved, { lesson, atoms: [atom], unit_id: 'u1', node_id: 'a1', lesson_mode: 'standard', lesson_scope: 'unit' });
  assert.doesNotMatch(saved.textContent, /Unit test|Start unit test/);
  unit.interactive.status = 'completed';
  const savedInteractive = document.createElement('div');
  window.renderSavedCourseLesson(savedInteractive, { lesson, atoms: [atom], unit_id: 'u1', node_id: 'a1', lesson_mode: 'interactive',
    lesson_scope: 'unit', session_id: 'session', section_index: 0, section_count: 1 });
  assert.doesNotMatch(savedInteractive.textContent, /Unit test|Start unit test/);
});

test('a new unit introduces its objective and offers both teaching modes', () => {
  const { window, document } = createFrontendDom();
  const atom = { node_id: 'a1', title: 'Graphs', objective: 'Explain edges', status: 'not_started' };
  const unit = { unit_id: 'u1', title: 'Graph basics', status: 'not_started', teaching_depth: 'standard',
    estimated_minutes: 8, atom_ids: ['a1'], learning_objectives: ['Explain edges'], lesson: null, interactive: null };
  const chapter = { index: 0, title: 'Chapter', units: [unit], quiz_required: false };
  const actions = [];
  Object.assign(window, { courseView: document.getElementById('course-view'), roadmap: { atoms: [atom], progress: {} },
    selectedAtomId: 'a1', courseBusy: false, chapterResult: null,
    courseAction: action => actions.push(action),
    courseButton: (label, action) => { const button = document.createElement('button'); button.textContent = window.t(label); button.onclick = action; return button; },
    appendCourseActionError: () => {}, renderAtomTestHistory: () => {}, appendNextAtomButton: () => {} });
  window.setUILanguage('en');
  window.renderUnitCourse(atom, chapter, unit);
  assert.match(document.body.textContent, /Next unit: Graph basics/);
  assert.match(document.body.textContent, /Learning objective: Explain edges/);
  for (const label of ['Teach this unit', 'Interactive lesson']) {
    [...document.querySelectorAll('button')].find(button => button.textContent === label).click();
  }
  assert.deepEqual(actions, ['teach_unit', 'interactive_start']);
  unit.learning_objectives = ['The learner can تعریف رگرسیون را بیان کند.'];
  window.setUILanguage('fa');
  window.renderUnitCourse(atom, chapter, unit);
  assert.match(document.body.textContent, /هدف یادگیری: یادگیرنده می‌تواند تعریف رگرسیون را بیان کند/);
  assert.doesNotMatch(document.body.textContent, /The learner can/);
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
