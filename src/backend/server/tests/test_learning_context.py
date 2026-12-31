import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / 'src' / 'backend' / 'server'), str(ROOT / 'src' / 'agent'),
                str(ROOT / 'src' / 'agent' / 'gen_graph')]

from persistence import learning_history
from tutor import agent_chat, learning_context


@pytest.fixture
def saved_learning(tmp_path, monkeypatch):
    monkeypatch.setenv('BACHELOR_PROJECT_DIR', str(tmp_path))
    monkeypatch.setattr(agent_chat, 'project', tmp_path)
    chat, document = 'chat-12345', 'a' * 64
    base = tmp_path / '.agent_chats' / chat / 'documents' / document
    base.mkdir(parents=True)
    state = {'atoms': {'atom-1': {'unit_id': 'unit-1', 'test': {'questions': [
        {'question': 'What is a graph?', 'topic': 'Graphs', 'answer': 'A'}]}}},
        'teaching_units': {'unit-1': {'lesson': {'title': 'Graphs', 'sections': [{'content': 'A graph has nodes.'}]}}}}
    (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    (base.parents[1] / 'user_path.json').write_text(json.dumps({'chat_id': chat, 'documents': {
        document: {'learning_log': [{'event': 'Studied graphs'}]}, 'b' * 64: {'learning_log': ['PRIVATE OTHER DOCUMENT']}}}), encoding='utf-8')
    request = {'chat_id': chat, 'document_id': document, 'action': 'atom_submit', 'node_id': 'atom-1',
               'answers': ['B'], 'test_id': 'test-1'}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'result': {'score': 35, 'review': [{'score': 35, 'selected': 'B'}]}})
    return chat, document


def test_marker_only_matches_explicit_leading_command():
    assert learning_context.requested('$ What did I score?')
    assert learning_context.requested('$What did I score?')
    assert learning_context.requested('  $')
    assert not learning_context.requested('What is $x$?')
    assert not learning_context.requested('$x$ is a variable')
    assert learning_context.requested('Explain $3 please')
    assert not learning_context.requested('The formula is $3$')


def test_numbered_atom_uses_displayed_order_and_overrides_selection(saved_learning, monkeypatch):
    from tutor import agent_tools
    chat, document = saved_learning
    base = learning_history._directory() / '.agent_chats' / chat / 'documents' / document
    state = json.loads((base / 'course.json').read_text(encoding='utf-8'))
    state['atoms']['atom-3'] = {'unit_id': 'unit-3', 'test': {'question': 'Third atom question'}}
    state['teaching_units']['unit-3'] = {'lesson': {'title': 'Third lesson', 'content': 'Third atom content'}}
    state['onboarding'] = {'status': 'complete', 'plan': {'chapters': [
        {'title': 'Plan', 'atom_ids': ['atom-3', 'atom-1']}]}}
    (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    monkeypatch.setattr(agent_tools, '_load_graph', lambda doc: {'topics': [
        {'node_id': 'atom-1', 'title': 'First'}, {'node_id': 'atom-3', 'title': 'Third'}]})
    context = learning_context.build(chat, document, 'Explain $۱', 'atom-1', 'unit-1')
    assert context['selected_atom_id'] == 'atom-3'
    assert context['selected_unit_id'] == 'unit-3'
    assert context['atom_references'][0]['title'] == 'Third'
    assert context['lessons'][0]['unit_id'] == 'unit-3'
    assert 'Third atom question' in json.dumps(context)
    missing = learning_context.build(chat, document, '$3', 'atom-1', 'unit-1')
    assert missing['selected_atom_id'] is None
    assert 'outside' in missing['atom_references'][0]['error']


def test_numbered_atom_reaches_model(saved_learning, monkeypatch, capsys):
    from tutor import agent_tools
    chat, document = saved_learning
    monkeypatch.setattr(agent_tools, '_load_graph', lambda doc: {'topics': [
        {'node_id': 'atom-1', 'title': 'Graphs'}]})
    sent = []
    def create(**kwargs):
        sent.append(kwargs['messages'])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[], content='Answer'))])
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), 'test'))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: [])
    agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'messages': [
        {'role': 'user', 'content': 'Explain $1'}]}, {'title': 'Course'}, document)
    assert json.loads(capsys.readouterr().out)['reply'] == 'Answer'
    assert 'atom_references' in sent[0][0]['content']
    assert 'Graphs' in sent[0][0]['content']
    assert 'What is a graph?' in sent[0][0]['content']
    assert sent[0][-1]['content'] == 'Explain $1'


def test_context_includes_lessons_attempts_and_log_for_selected_course(saved_learning):
    chat, document = saved_learning
    context = learning_context.build(chat, document, '$ What did I score on graphs?', 'atom-1')
    text = json.dumps(context)
    assert 'A graph has nodes.' in text
    assert 'What is a graph?' in text
    assert '35' in text
    assert 'Studied graphs' in text
    assert 'PRIVATE OTHER DOCUMENT' not in text
    assert context['selected_unit_id'] == 'unit-1'


def test_chat_includes_current_lesson_and_marker_requests_saved_history(saved_learning, monkeypatch, capsys):
    chat, document = saved_learning
    prompts = []
    class Completions:
        def create(self, **kwargs):
            prompts.append(kwargs['messages'][0]['content'])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[], content='Answer'))])
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=Completions())), 'test'))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: [])
    for question in ('Explain graphs', '$ What did I score on graphs?'):
        agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'node_id': 'atom-1',
                              'messages': [{'role': 'user', 'content': question}]}, {'title': 'Course'}, document)
        assert json.loads(capsys.readouterr().out)['reply'] == 'Answer'
    assert 'A graph has nodes.' in prompts[0]
    assert 'Studied graphs' not in prompts[0]
    assert 'A graph has nodes.' in prompts[1]
    assert 'Studied graphs' in prompts[1]
    assert 'What is a graph?' in prompts[1]
    assert 'PRIVATE OTHER DOCUMENT' not in prompts[1]


def test_quiz_results_and_separate_lesson_and_activity_budgets(saved_learning):
    chat, document = saved_learning
    base = learning_history._directory() / '.agent_chats' / chat / 'documents' / document
    state = json.loads((base / 'course.json').read_text(encoding='utf-8'))
    for index in range(20):
        state['teaching_units'][f'unit-{index + 2}'] = {'lesson': {'title': 'گراف', 'content': 'متن فارسی گراف ' * 700}}
    (base / 'course.json').write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
    quiz_id = 'quiz-1234567890'
    (base / f'quiz-{quiz_id}.json').write_text(json.dumps({'questions': [
        {'question': 'Quiz question', 'topic': 'Graphs', 'answer': 'A'}]}), encoding='utf-8')
    request = {'chat_id': chat, 'document_id': document, 'action': 'quiz_submit',
               'quiz_id': quiz_id, 'answers': ['B']}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'score': 45, 'review': [{'score': 45, 'selected': 'B'}]})
    context = learning_context.build(chat, document, '$ نتیجه آزمون گراف چیست؟', 'atom-1')
    quiz = next(item for item in context['activities'] if item['action'] == 'quiz_submit')
    assert quiz['result']['score'] == 45
    assert quiz['context']['question_answers'][0]['question']['question'] == 'Quiz question'
    assert any(item['unit_id'] == 'unit-1' for item in context['lessons'])
    assert context['omitted_lessons'] > 0
    assert len(json.dumps(context, ensure_ascii=False).encode('utf-8')) <= 16000


def test_context_chat_bounds_large_conversation(saved_learning, monkeypatch, capsys):
    chat, document = saved_learning
    requests = []
    class Completions:
        def create(self, **kwargs):
            requests.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[], content='Answer'))])
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=Completions())), 'test'))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: [])
    messages = [{'role': 'user' if index % 2 == 0 else 'assistant', 'content': 'توضیح فارسی ' * 400} for index in range(18)]
    messages.append({'role': 'user', 'content': '$ نتیجه آزمون چیست؟'})
    agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'messages': messages}, {'title': 'Course'}, document)
    capsys.readouterr()
    sent = requests[0]['messages']
    assert sent[-1]['content'] == '$ نتیجه آزمون چیست؟'
    assert sum(len(item['content'].encode('utf-8')) for item in sent[1:]) <= 10000
    assert 'conversation' in sent[0]['content'] and 'omitted' in sent[0]['content']


def test_context_survives_the_agent_tool_call_loop(saved_learning, monkeypatch, capsys):
    chat, document = saved_learning
    sent = []
    call = SimpleNamespace(id='call-1', function=SimpleNamespace(name='read_graph', arguments='{}'))
    class ToolMessage:
        tool_calls = [call]
        def model_dump(self, **kwargs):
            return {'role': 'assistant', 'tool_calls': [{'id': 'call-1', 'type': 'function',
                    'function': {'name': 'read_graph', 'arguments': '{}'}}]}
    class Completions:
        def create(self, **kwargs):
            sent.append(list(kwargs['messages']))
            message = ToolMessage() if len(sent) == 1 else SimpleNamespace(tool_calls=[], content='Score: 35')
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=Completions())), 'test'))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: ['read_graph'])
    monkeypatch.setattr(agent_chat, 'dispatch_tool', lambda *args: {'course': 'Course'})
    agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'node_id': 'atom-1',
                          'messages': [{'role': 'user', 'content': '$ What was my score?'}]}, {'title': 'Course'}, document)
    response = json.loads(capsys.readouterr().out)
    assert response['reply'] == 'Score: 35'
    assert response['tools'] == ['read_graph']
    assert 'What is a graph?' in sent[0][0]['content']
    assert sent[1][0]['content'] == sent[0][0]['content']
    assert sent[1][-1]['role'] == 'tool'


@pytest.mark.parametrize('unit_id, interactive, expected', [('unit-1', False, True), (None, False, False), ('unit-1', True, False)])
def test_chat_unit_test_tool_uses_selected_unit(saved_learning, monkeypatch, capsys, unit_id, interactive, expected):
    chat, document = saved_learning
    if interactive:
        base = learning_history._directory() / '.agent_chats' / chat / 'documents' / document
        state = json.loads((base / 'course.json').read_text(encoding='utf-8'))
        state['teaching_units']['unit-1']['interactive'] = {'status': 'waiting_for_answer'}
        (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    requests = []
    call = SimpleNamespace(id='test-call', function=SimpleNamespace(name='start_unit_test', arguments='{}'))
    class ToolMessage:
        tool_calls = [call]
        def model_dump(self, **kwargs):
            return {'role': 'assistant', 'tool_calls': [{'id': 'test-call', 'type': 'function',
                    'function': {'name': 'start_unit_test', 'arguments': '{}'}}]}
    class Completions:
        def create(self, **kwargs):
            requests.append(list(kwargs['messages']))
            message = ToolMessage() if len(requests) == 1 else SimpleNamespace(tool_calls=[], content='Ready.')
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=Completions())), 'test'))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: ['start_unit_test'])
    agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'node_id': 'atom-1', 'unit_id': unit_id,
                          'messages': [{'role': 'user', 'content': 'I am ready for the unit test'}]}, {'title': 'Course'}, document)
    response = json.loads(capsys.readouterr().out)
    if expected:
        assert response['course_action'] == {'action': 'unit_test', 'unit_id': 'unit-1', 'node_id': 'atom-1'}
    else:
        assert response['course_action'] is None
    assert json.loads(requests[1][-1]['content'])['ok'] is expected
    if interactive:
        assert 'unavailable for interactive lessons' in json.loads(requests[1][-1]['content'])['error']


def test_relevant_older_assessment_is_retrieved(saved_learning):
    chat, document = saved_learning
    with learning_history._connect() as connection:
        connection.executemany(
            "INSERT INTO learning_activity (chat_id, document_id, action, status, request, context, response) "
            "VALUES (?, ?, 'chapter_submit', 'completed', '{}', ?, ?)",
            [(chat, document, json.dumps({'chapter': f'Other {index}'}),
              json.dumps({'result': {'result': {'score': 80}}})) for index in range(305)])
    context = learning_context.build(chat, document, '$ What was my graph result?', 'atom-1')
    assert any(item['action'] == 'atom_submit' and item['result']['score'] == 35 for item in context['activities'])
    assert context['omitted_activities'] > 0


@pytest.mark.skipif(os.environ.get('LMS_RUN_LIVE_CONTEXT_TESTS') != '1', reason='Live provider test is opt-in')
@pytest.mark.parametrize('language', ['en', 'fa'])
def test_live_provider_answers_from_saved_assessment(saved_learning, monkeypatch, capsys, language):
    from dotenv import load_dotenv
    from process.model_client import tutor_client
    load_dotenv(ROOT / '.env')
    chat, document = saved_learning
    if language == 'fa':
        base = learning_history._directory() / '.agent_chats' / chat / 'documents' / document
        state = json.loads((base / 'course.json').read_text(encoding='utf-8'))
        for index in range(20):
            state['teaching_units'][f'extra-{index}'] = {'lesson': {'title': 'درس تکمیلی',
                'content': 'این یک متن فارسی درباره موضوعات علمی است. ' * 200}}
        (base / 'course.json').write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        for index in range(15):
            request = {'chat_id': chat, 'document_id': document, 'action': 'chapter_submit',
                       'chapter': f'درس {index}', 'answers': ['پاسخ'], 'quiz_id': f'quiz-{index:012d}'}
            activity = learning_history.begin(request)
            learning_history.finish(activity, request, {'result': {'score': 70 + index, 'review': []}})
    client, model = tutor_client()
    client = client.with_options(max_retries=0, timeout=45.0)
    usage = []
    class Completions:
        def create(self, **kwargs):
            response = client.chat.completions.create(**kwargs)
            usage.append(response.usage)
            return response
    monkeypatch.setattr(agent_chat, '_client', lambda: (SimpleNamespace(chat=SimpleNamespace(completions=Completions())), model))
    monkeypatch.setattr(agent_chat, 'allowed_tools', lambda: ['read_graph'])
    monkeypatch.setattr(agent_chat, 'dispatch_tool', lambda *args: {'topics': [{'node_id': 'atom-1', 'title': 'Graphs'}]})
    monkeypatch.setenv('AGENT_MAX_TOKENS', '1800')
    question = ('$ نمره آزمون گراف با شناسه test-1 چند بود؟ عدد دقیق را بگو.' if language == 'fa' else
                '$ What was my graph test score? Give the exact number.')
    from knowledge_graph.language import teaching_language_context
    with teaching_language_context(language):
        agent_chat._dispatch({'chat_id': chat, 'document_id': document, 'node_id': 'atom-1', 'language': language,
                              'messages': [{'role': 'user', 'content': question}]},
                             {'title': 'Course'}, document)
    reply = json.loads(capsys.readouterr().out)['reply']
    assert '35' in reply.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789'))
    assert usage and all(item and item.prompt_tokens > 0 for item in usage)
    assert sum(item.prompt_tokens for item in usage) < 8000
    print('Live provider language:', language, 'calls:', len(usage), 'input tokens:', sum(item.prompt_tokens for item in usage),
          'output tokens:', sum(item.completion_tokens for item in usage))
