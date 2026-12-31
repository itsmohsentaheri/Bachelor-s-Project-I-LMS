import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import learning_history


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("BACHELOR_PROJECT_DIR", str(tmp_path))
    base = tmp_path / ".agent_chats" / "chat-12345" / "documents" / ("a" * 64)
    base.mkdir(parents=True)
    return tmp_path, base


def test_assessment_journal_preserves_questions_and_every_attempt(workspace):
    root, base = workspace
    question = {"question": "Explain a graph", "type": "explanatory", "expected_answer": "A set of nodes"}
    state = {"atoms": {"atom-1": {"test": {"id": "test-1", "questions": [question]}}}}
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "atom_submit",
               "node_id": "atom-1", "test_id": "test-1", "answers": ["My answer"]}
    first = learning_history.begin(request)
    state["atoms"]["atom-1"]["test"] = None
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    learning_history.finish(first, request, {"result": {"score": 75}})
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        action, status, context, response = connection.execute(
            "SELECT action, status, context, response FROM learning_activity").fetchone()
    assert (action, status) == ("atom_submit", "completed")
    assert json.loads(context)["question_answers"] == [{"question": question, "user_answer": "My answer"}]
    assert json.loads(context)["node_id"] == "atom-1"
    assert json.loads(response)["result"]["result"]["score"] == 75


def test_quiz_and_interactive_context_survive_session_changes(workspace):
    root, base = workspace
    quiz_id = "quiz-id-12345678"
    quiz = {"questions": [{"question": "Why?", "type": "explanatory"}]}
    (base / f"quiz-{quiz_id}.json").write_text(json.dumps(quiz), encoding="utf-8")
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "quiz_submit",
               "quiz_id": quiz_id, "answers": ["Because"]}
    activity = learning_history.begin(request)
    (base / f"quiz-{quiz_id}.json").unlink()
    learning_history.finish(activity, request, {"score": 100})
    state = {"teaching_units": {"unit-1": {"interactive": {
        "section": {"title": "Section", "atom_ids": ["atom-1"]},
        "question": {"id": "q1", "question": "How?", "atom_id": "atom-1"}}}}}
    (base / "course.json").write_text(json.dumps(state), encoding="utf-8")
    request = {**request, "action": "interactive_answer", "unit_id": "unit-1", "answer": "Like this"}
    learning_history.begin(request)
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        contexts = [json.loads(row[0]) for row in connection.execute("SELECT context FROM learning_activity ORDER BY id")]
    assert contexts[0]["question_answers"][0]["question"]["question"] == "Why?"
    assert contexts[0]["question_answers"][0]["user_answer"] == "Because"
    assert contexts[1]["interactive"]["section"]["atom_ids"] == ["atom-1"]
    assert contexts[1]["question_answer"]["question"]["question"] == "How?"
    assert contexts[1]["question_answer"]["user_answer"] == "Like this"


def test_failed_request_keeps_user_message(workspace):
    root, _ = workspace
    request = {"chat_id": "chat-12345", "document_id": "a" * 64,
               "messages": [{"role": "user", "content": "A question"}]}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, error=ValueError("Unavailable"))
    with sqlite3.connect(root / ".local_data" / "learning_history.sqlite3") as connection:
        status, saved, error = connection.execute("SELECT status, request, error FROM learning_activity").fetchone()
    assert status == "failed"
    assert json.loads(saved)["messages"][0]["content"] == "A question"
    assert error == "Unavailable"


def test_conversation_is_central_scoped_and_migrates_only_once(workspace):
    chat_id, document_id = 'chat-12345', 'a' * 64
    legacy = [{'role': 'user', 'content': 'Earlier question'}, {'role': 'assistant', 'content': 'Earlier answer'}]
    assert learning_history.conversation(chat_id, document_id, legacy) == legacy
    learning_history.append_message(chat_id, document_id, 'message-123', 'user', 'What comes later?', 'atom-1', 'unit-1')
    learning_history.append_message(chat_id, document_id, 'message-123', 'assistant', 'The next topic.')
    learning_history.append_message(chat_id, document_id, 'message-123', 'assistant', 'Duplicate')
    learning_history.append_message('other-chat', document_id, 'message-123', 'user', 'Private')
    assert len(learning_history.conversation(chat_id, document_id)) == 4
    result = learning_history.search_conversation(chat_id, document_id, 'later')
    assert result['messages'][0]['node_id'] == 'atom-1'
    assert len(result['messages']) == 1
    assert learning_history.search_conversation(chat_id, document_id, limit=2)['next_offset'] == 2
    learning_history.clear_conversation(chat_id, document_id)
    assert learning_history.conversation(chat_id, document_id, legacy) == []
    assert learning_history.conversation('other-chat', document_id)[0]['content'] == 'Private'


def test_legacy_conversation_import_batches_are_retryable_and_clear_is_final(workspace):
    chat_id, document_id = 'chat-12345', 'a' * 64
    first = [{'role': 'user', 'content': 'First'}]
    second = [{'role': 'assistant', 'content': 'Second'}]
    assert learning_history.import_conversation_batch(chat_id, document_id, first, 0, False)
    assert learning_history.import_conversation_batch(chat_id, document_id, first, 0, False)
    assert not learning_history.import_conversation_batch(chat_id, document_id, second, 1, True)
    assert [item['content'] for item in learning_history.conversation(chat_id, document_id)] == ['First', 'Second']
    learning_history.clear_conversation(chat_id, document_id)
    assert not learning_history.import_conversation_batch(chat_id, document_id, first, 0, False)
    assert learning_history.conversation(chat_id, document_id) == []


def test_question_history_includes_attempts_interactive_and_unanswered_without_leaking_answers(workspace):
    chat_id, document_id = 'chat-12345', 'a' * 64
    question = {'question': 'Which?', 'type': 'multiple_choice', 'options': {'A': 'One', 'B': 'Two'}, 'answer': 'B'}
    with learning_history._connect() as connection:
        def add(action, request, context, result, chat=chat_id):
            connection.execute("INSERT INTO learning_activity (chat_id, document_id, action, status, request, context, response) "
                               "VALUES (?, ?, ?, 'completed', ?, ?, ?)",
                               (chat, document_id, action, json.dumps(request), json.dumps(context), json.dumps({'result': result})))
        add('unit_test', {'unit_id': 'u1'}, {}, {'chapters': [{'title': 'Chapter', 'units': [
            {'unit_id': 'u1', 'assessment': {'id': 'test-1', 'questions': [question]}}]}]})
        add('unit_submit', {'unit_id': 'u1', 'test_id': 'test-1'}, {'chapter': 'Chapter', 'question_answers': [
            {'question': question, 'user_answer': 'A'}]}, {'result': {'review': [{'answer': 'B', 'correct': False, 'explanation': 'Two is right.'}]}})
        add('unit_submit', {'unit_id': 'u1', 'test_id': 'test-2'}, {'question_answers': [
            {'question': question, 'user_answer': 'B'}]}, {'result': {'review': [{'answer': 'B', 'correct': True}]}})
        add('quiz_generate', {}, {}, {'quiz_id': 'pending-test', 'questions': [{'question': 'Pending?', 'options': {'A': 'Yes'}}]})
        add('interactive_answer', {'unit_id': 'u1'}, {'question_answer': {'question': {
            'question': 'Why?', 'expected_reasoning': 'Because.'}, 'user_answer': 'My reasoning'}}, {})
        add('unit_submit', {}, {'question_answers': [{'question': {'question': 'Private'}, 'user_answer': 'Secret'}]}, {}, 'other-chat')
    learning_history.append_message(chat_id, document_id, 'assistant-1', 'assistant', 'Can you explain?')
    learning_history.append_message(chat_id, document_id, 'user-1', 'user', 'My explanation')
    history = learning_history.question_history(chat_id, document_id)
    attempts = [item for item in history if item['question'] == 'Which?']
    assert len(attempts) == 2
    assert {(item['answer'], item['correct_answer']) for item in attempts} == {('A', 'B'), ('B', 'B')}
    pending = next(item for item in history if item['question'] == 'Pending?')
    assert pending['answer'] is None and pending['correct_answer'] is None
    interactive = next(item for item in history if item['question'] == 'Why?')
    assert interactive['answer'] == 'My reasoning' and interactive['correct_answer'] == 'Because.'
    assert next(item for item in history if item['question'] == 'Can you explain?')['answer'] == 'My explanation'
    assert not any(item['question'] == 'Private' for item in history)


def test_teaching_exchanges_are_searchable_by_the_assistant(workspace):
    _, base = workspace
    (base / 'course.json').write_text(json.dumps({'teaching_units': {'unit-1': {'interactive': {
        'question': {'question': 'Why are edges useful?'}}}}}), encoding='utf-8')
    request = {'chat_id': 'chat-12345', 'document_id': 'a' * 64, 'action': 'interactive_answer',
               'unit_id': 'unit-1', 'answer': 'Edges connect nodes'}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'chapters': [{'units': [{'unit_id': 'unit-1',
        'interactive': {'feedback': 'Correct'}}]}]})
    results = learning_history.search_teaching_conversation('chat-12345', 'a' * 64, 'Edges')
    assert results['activities'][0]['user'] == 'Edges connect nodes'
    assert results['activities'][0]['question']['question'] == 'Why are edges useful?'
    assert results['activities'][0]['assistant']['feedback'] == 'Correct'
    assert learning_history.search_teaching_conversation('other-chat', 'a' * 64)['activities'] == []


def test_interactive_exchanges_remain_in_conversation_after_progress_and_retries(workspace):
    _, base = workspace
    chat_id, document_id = 'chat-12345', 'a' * 64
    state = {'teaching_units': {'unit-1': {'interactive': {'session_id': 'session-1',
        'question': {'question': 'چرا؟', 'expected_reasoning': 'Private rubric'}}}}}
    (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    request = {'chat_id': chat_id, 'document_id': document_id, 'action': 'interactive_answer',
               'node_id': 'atom-1', 'unit_id': 'unit-1', 'session_id': 'session-1',
               'submission_id': 'submission-1', 'answer': 'چون ارتباط دارد'}
    for _ in range(2):
        activity = learning_history.begin(request)
        learning_history.finish(activity, request, {'chapters': []})
    state['teaching_units']['unit-1']['interactive']['question'] = {'question': 'پرسش بعدی؟'}
    (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    followup = {**request, 'action': 'interactive_clarify', 'submission_id': 'submission-2', 'answer': 'لطفاً توضیح بده'}
    activity = learning_history.begin(followup)
    learning_history.finish(activity, followup, {'chapters': []})
    messages = learning_history.conversation(chat_id, document_id)
    assert [(item['role'], item['content']) for item in messages] == [
        ('assistant', 'چرا؟'), ('user', 'چون ارتباط دارد'),
        ('assistant', 'پرسش بعدی؟'), ('user', 'لطفاً توضیح بده')]
    assert [item['kind'] for item in messages] == ['interactive_question', 'interactive_answer'] * 2
    assert 'Private rubric' not in json.dumps(messages)
    assert learning_history.conversation('other-chat', document_id) == []
    learning_history.clear_conversation(chat_id, document_id)
    assert learning_history.conversation(chat_id, document_id) == []


def test_interactive_feedback_remains_in_order_after_continuing(workspace):
    _, base = workspace
    chat_id, document_id = 'chat-12345', 'a' * 64
    (base / 'course.json').write_text(json.dumps({'teaching_units': {'u1': {'interactive': {
        'session_id': 'session', 'question': {'question': 'Why?'}}}}}), encoding='utf-8')
    request = {'chat_id': chat_id, 'document_id': document_id, 'action': 'interactive_answer',
               'unit_id': 'u1', 'session_id': 'session', 'submission_id': 'answer-1', 'answer': 'Because'}
    response = {'chapters': [{'units': [{'unit_id': 'u1', 'interactive': {
        'session_id': 'session', 'section_index': 0, 'feedback': 'Correct!'}}]}]}
    for _ in range(2):
        activity = learning_history.begin(request)
        learning_history.finish(activity, request, response)
    request = {**request, 'action': 'interactive_continue', 'submission_id': 'continue-1'}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'chapters': [{'units': [{'unit_id': 'u1', 'interactive': {
        'session_id': 'session', 'section_index': 1, 'section': {'title': 'Next', 'content': 'Next section'}}}]}]})
    messages = learning_history.conversation(chat_id, document_id)
    assert [message['kind'] for message in messages] == [
        'interactive_question', 'interactive_answer', 'interactive_feedback', 'course_lesson']
    assert messages[2]['content'] == 'Correct!'
    assert messages[2]['session_id'] == 'session'
    assert messages[2]['section_index'] == 0


@pytest.mark.parametrize('language, text', [('en', 'passed this unit'), ('fa', 'این واحد را گذراندید')])
def test_interactive_completion_remains_in_conversation_without_retry_duplicates(workspace, language, text):
    _, base = workspace
    chat_id, document_id = 'chat-12345', 'a' * 64
    session = {'session_id': 'session', 'section_index': 0, 'status': 'ready_to_continue', 'language': language,
               'section': {'title': 'Section', 'content': 'Explanation', 'atom_ids': ['a1']}}
    (base / 'course.json').write_text(json.dumps({'teaching_units': {'u1': {'interactive': session}}}), encoding='utf-8')
    request = {'chat_id': chat_id, 'document_id': document_id, 'action': 'interactive_continue',
               'unit_id': 'u1', 'session_id': 'session', 'submission_id': 'continue-1'}
    response = {'chapters': [{'title': 'Chapter', 'units': [{'unit_id': 'u1', 'atom_ids': ['a1'],
                 'status': 'complete', 'interactive': {**session, 'status': 'completed'}}]}]}
    for _ in range(2):
        activity = learning_history.begin(request)
        learning_history.finish(activity, request, response)
    messages = learning_history.conversation(chat_id, document_id)
    assert len(messages) == 1
    assert messages[0]['kind'] == 'interactive_unit_result'
    assert messages[0]['passed'] is True
    assert messages[0]['node_id'] == 'a1'
    assert text in messages[0]['content']
    assert learning_history.conversation(chat_id, document_id) == messages
    learning_history.clear_conversation(chat_id, document_id)
    assert learning_history.conversation(chat_id, document_id) == []


def test_progress_file_keeps_each_attempt_and_topic_scores(workspace):
    _, base = workspace
    question = {"question": "What is a graph?", "topic": "Graphs", "node_id": "atom-1"}
    request = {"chat_id": "chat-12345", "document_id": "a" * 64, "action": "unit_submit",
               "unit_id": "unit-1", "answers": ["answer"]}
    for score in (20, 60, 95):
        (base / "course.json").write_text(json.dumps({"teaching_units": {"unit-1": {
            "assessment": {"questions": [question]}}}}), encoding="utf-8")
        activity = learning_history.begin(request)
        learning_history.finish(activity, request, {"result": {"score": score, "review": [
            {"question": question["question"], "selected": "answer", "score": score}]}})
    progress = json.loads((base / "learning-progress.json").read_text(encoding="utf-8"))
    assert [attempt["score"] for attempt in progress["attempts"]] == [20, 60, 95]
    assert [attempt["questions"][0]["topic"] for attempt in progress["attempts"]] == ["Graphs"] * 3
    assert [attempt["questions"][0]["score"] for attempt in progress["attempts"]] == [20, 60, 95]


@pytest.mark.parametrize('passed,language', [(True, 'en'), (False, 'fa')])
def test_unit_test_transcript_persists_in_chat(workspace, passed, language):
    _, base = workspace
    question = {'question': 'What is an edge?', 'options': {'A': 'A connection', 'B': 'A node'}}
    (base / 'course.json').write_text(json.dumps({'teaching_units': {'unit-1': {
        'assessment': {'questions': [question]}}}}), encoding='utf-8')
    request = {'chat_id': 'chat-12345', 'document_id': 'a' * 64, 'action': 'unit_submit',
               'node_id': 'atom-1', 'unit_id': 'unit-1', 'answers': ['A'], 'language': language}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'result': {'score': 100 if passed else 40, 'passed': passed,
        'review': [{'explanation': 'Feedback'}]}})
    messages = learning_history.conversation(request['chat_id'], request['document_id'])
    assert [message['role'] for message in messages] == ['assistant', 'assistant']
    assert 'What is an edge?' in messages[0]['content']
    assert 'A. A connection' in messages[0]['content']
    assert messages[0]['kind'] == 'unit_test_question'
    assert messages[0]['question']['options'] == question['options']
    assert messages[0]['selected'] == 'A'
    assert messages[1]['kind'] == 'unit_test_result'
    assert messages[1]['passed'] is passed
    assert messages[1]['unit_id'] == 'unit-1'
    assert ('passed' if passed else 'مرور') in messages[1]['content']
    learning_history.finish(activity, request, {'result': {'score': 100 if passed else 40, 'passed': passed}})
    assert len(learning_history.conversation(request['chat_id'], request['document_id'])) == 2


@pytest.mark.parametrize('language', ['en', 'fa'])
def test_chapter_success_message_is_saved_only_after_passing(workspace, language):
    request = {'chat_id': 'chat-12345', 'document_id': 'a' * 64, 'action': 'chapter_submit',
               'chapter': 'Graphs', 'answers': ['A'], 'language': language}
    activity = learning_history.begin(request)
    failed = {'chapters': [{'title': 'Graphs', 'quiz_complete': False}, {'title': 'Trees'}], 'result': {'score': 50}}
    learning_history.finish(activity, request, failed)
    assert learning_history.conversation(request['chat_id'], request['document_id']) == []
    activity = learning_history.begin(request)
    passed = {'chapters': [{'title': 'Graphs', 'quiz_complete': True}, {'title': 'Trees'}], 'result': {'score': 100}}
    learning_history.finish(activity, request, passed)
    learning_history.finish(activity, request, passed)
    messages = learning_history.conversation(request['chat_id'], request['document_id'])
    assert len(messages) == 1
    assert messages[0]['kind'] == 'chapter_test_result'
    assert messages[0]['chapter_title'] == 'Graphs'
    assert ('mastered' if language == 'en' else 'مسلط') in messages[0]['content']
    assert ('next chapter' if language == 'en' else 'فصل بعد') in messages[0]['content']


def test_lesson_history_survives_navigation_and_clear(workspace):
    chat_id, document_id = 'chat-12345', 'a' * 64
    learning_history.conversation(chat_id, document_id)
    def record(unit_id, text):
        request = {'chat_id': chat_id, 'document_id': document_id, 'action': 'teach_unit', 'unit_id': unit_id}
        activity = learning_history.begin(request)
        lesson = {'teaching_language': 'en', 'sections': [{'title': unit_id, 'content': text}]}
        response = {'chapters': [{'units': [{'unit_id': unit_id, 'atom_ids': ['a1'], 'lesson': lesson}]}],
                    'atoms': [{'node_id': 'a1', 'title': 'Graphs', 'related_resources': []}]}
        learning_history.finish(activity, request, response)
        return activity
    record('u1', 'First explanation')
    record('u2', 'Second explanation')
    messages = learning_history.conversation(chat_id, document_id)
    assert [message['unit_id'] for message in messages] == ['u1', 'u2']
    assert messages[0]['lesson']['sections'][0]['content'] == 'First explanation'
    assert messages[0]['atoms'][0]['title'] == 'Graphs'
    assert learning_history.conversation('other-chat', document_id) == []
    assert learning_history.search_teaching_conversation(chat_id, document_id, 'First explanation')['activities'][0]['assistant']['sections'][0]['content'] == 'First explanation'
    learning_history.clear_conversation(chat_id, document_id)
    assert learning_history.conversation(chat_id, document_id) == []
    record('u3', 'New explanation')
    assert [message['unit_id'] for message in learning_history.conversation(chat_id, document_id)] == ['u3']


def test_interactive_history_preserves_new_sections_only(workspace):
    chat_id, document_id = 'chat-12345', 'a' * 64
    def record(action, index, previous_index=None):
        _, base = workspace
        (base / 'course.json').write_text(json.dumps({'teaching_units': {'u1': {'interactive': {
            'session_id': 'session', 'section_index': previous_index}}}}), encoding='utf-8')
        request = {'chat_id': chat_id, 'document_id': document_id, 'action': action, 'unit_id': 'u1'}
        activity = learning_history.begin(request)
        interactive = {'session_id': 'session', 'section_index': index, 'language': 'en',
                       'section': {'title': f'Section {index}', 'content': f'Explanation {index}'}}
        learning_history.finish(activity, request, {'chapters': [{'units': [{'unit_id': 'u1', 'interactive': interactive}]}]})
    record('interactive_start', 0)
    record('interactive_continue', 1, 0)
    record('interactive_continue', 1, 1)
    messages = learning_history.conversation(chat_id, document_id)
    assert [message['section_index'] for message in messages] == [0, 1]
    assert messages[0]['lesson']['sections'][0]['content'] == 'Explanation 0'


def test_atom_lesson_is_available_in_conversation_history(workspace):
    request = {'chat_id': 'chat-12345', 'document_id': 'a' * 64, 'action': 'teach', 'node_id': 'a1'}
    activity = learning_history.begin(request)
    lesson = {'sections': [{'title': 'Graphs', 'content': 'Edges connect nodes.'}]}
    learning_history.finish(activity, request, {'atoms': [{'node_id': 'a1', 'lesson': lesson}]})
    message = learning_history.conversation(request['chat_id'], request['document_id'])[0]
    assert message['unit_id'] == 'a1'
    assert message['lesson'] == lesson
