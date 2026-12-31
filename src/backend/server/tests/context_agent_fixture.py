"""Exercise the agent process with a deterministic offline chat provider."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

from knowledge_graph.sources import chunk_store
from persistence import learning_history
from tutor import agent_chat
from tutor import agent_tools

root = Path(os.environ['BACHELOR_PROJECT_DIR'])
chat_id = 'chat-12345'
document_id = 'a' * 64
base = root / '.agent_chats' / chat_id / 'documents' / document_id
base.mkdir(parents=True, exist_ok=True)
if not (base / 'course.json').exists():
    state = {'atoms': {'atom-1': {'unit_id': 'unit-1'}}, 'teaching_units': {
        'unit-1': {'lesson': {'title': 'Graphs', 'sections': [{'content': 'Graphs have nodes and edges.'}]}}}}
    (base / 'course.json').write_text(json.dumps(state), encoding='utf-8')
    (base.parents[1] / 'user_path.json').write_text(json.dumps({'chat_id': chat_id, 'documents': {
        document_id: {'learning_log': [{'event': 'Studied graphs'}]}}}), encoding='utf-8')
    quiz_id = 'quiz-1234567890'
    (base / f'quiz-{quiz_id}.json').write_text(json.dumps({'questions': [
        {'question': 'What is a graph?', 'topic': 'Graphs', 'answer': 'A'}]}), encoding='utf-8')
    request = {'action': 'quiz_submit', 'chat_id': chat_id, 'document_id': document_id,
               'quiz_id': quiz_id, 'answers': ['B']}
    activity = learning_history.begin(request)
    learning_history.finish(activity, request, {'score': 35, 'review': [{'score': 35, 'selected': 'B'}]})

agent_chat.authorize_document = lambda *args, **kwargs: {'title': 'Course'}
chunk_store.has_document = lambda *_: True
chunk_store.load_chunks = lambda *_: [{'content': 'English source'}]
agent_chat.allowed_tools = lambda: []
agent_tools._load_graph = lambda *_: {'topics': [
    {'node_id': 'atom-1', 'title': 'Graphs', 'learning_objective': 'Explain nodes', 'topic': 'Basics', 'toc_order': 0},
    {'node_id': 'atom-2', 'title': 'Trees', 'learning_objective': 'Explain trees', 'topic': 'Later', 'toc_order': 1},
], 'prerequisites': [], 'candidate_prerequisites': [{'prerequisite_id': 'atom-1', 'dependent_id': 'atom-2'}]}

def create(**kwargs):
    with (root / 'model-requests.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(kwargs, ensure_ascii=False) + '\n')
    system = kwargs['messages'][0]['content']
    reply = 'Your quiz score was 35.' if 'What is a graph?' in system and '35' in system else 'Context missing.'
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[], content=reply))])

agent_chat._client = lambda: (SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), 'offline-test-model')

if __name__ == '__main__':
    try:
        agent_chat.main()
    except Exception as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        raise SystemExit(1)
