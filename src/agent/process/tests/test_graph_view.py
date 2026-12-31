import sys
import json
import pytest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'gen_graph'),
                str(Path(__file__).resolve().parents[3] / 'backend' / 'server')]

from process.stages.stage_02_adaptive_teaching import course


def test_graph_view_preserves_relationships_and_runtime_state(tmp_path):
    from knowledge_graph.stages.stage_08_review_publish import neo4j_store

    resources = [{'title': 'Chapter book', 'url': 'https://openlibrary.org/works/OL42W', 'kind': 'book'}]
    graph = {'document_id': 'd' * 64, 'version': 7, 'course': 'Example', 'mode': 'knowledge_graph',
             'topics': [{'node_id': 'a', 'title': 'First', 'topic': 'Chapter', 'learning_objective': 'Understand A', 'chunk_ids': ['source'], 'related_resources': resources},
                        {'node_id': 'b', 'title': 'Second', 'topic': 'Chapter', 'related_resources': resources}],
             'prerequisites': [], 'candidate_prerequisites': [{'prerequisite_id': 'a', 'dependent_id': 'b'}]}
    state = {'opening_complete': True, 'final_complete': False, 'chapters': {}, 'teaching_plans': {}, 'teaching_units': {},
             'atoms': {'a': {'status': 'complete', 'score': 91}, 'b': {'status': 'not_started', 'score': None}},
             'graph_resources': [{'id': 'r1', 'graph_version': 7, 'atom_id': 'a', 'title': 'Further reading', 'url': 'https://openlibrary.org/works/OL123W', 'kind': 'book'}],
             'onboarding': {'status': 'complete', 'plan': {'chapters': [{'title': 'Plan', 'atom_ids': ['a', 'b']}]}}}

    class Session:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def run(self, query, **kwargs):
            if 'IN_TOPIC' in query:
                return [{'atom_id': 'a', 'topic': 'Chapter'}, {'atom_id': 'b', 'topic': 'Chapter'}]
            return [{'title': 'Chapter'}]

    chat_path = tmp_path / 'chat-12345'
    chat_path.mkdir()
    (chat_path / 'user_path.json').write_text(json.dumps({'chat_id': 'chat-12345', 'documents': {'d' * 64: {'topics': [
        {'node_id': 'a', 'status': 'mastered'}]}}}), encoding='utf-8')
    state_path = chat_path / 'documents' / ('d' * 64) / 'course.json'
    with patch.object(course, '_load_graph', return_value=graph), patch.object(course, '_state', return_value=state), \
         patch.object(neo4j_store, 'open_session', Session), patch.object(course, '_path', return_value=state_path):
        result = course.graph_view('d' * 64, 'chat-12345')
    nodes = {node['id']: node for node in result['nodes']}
    assert nodes['a']['score'] == 91
    assert nodes['a']['status'] == 'complete'
    assert nodes['a']['mastery'] == 'mastered'
    assert nodes['a']['source_refs'] == ['source']
    assert nodes['a']['related_resources'] == resources
    assert nodes['b']['related_resources'] == resources
    assert nodes['b']['available'] is True
    assert nodes['resource:r1']['title'] == 'Further reading'
    assert {'source': 'resource:r1', 'target': 'a', 'type': 'RESOURCE_FOR'} in result['edges']
    assert {'source': 'a', 'target': 'topic:Chapter', 'type': 'IN_TOPIC'} in result['edges']
    assert {'source': 'a', 'target': 'b', 'type': 'CANDIDATE_PREREQUISITE_OF', 'active': True, 'rationale': ''} in result['edges']


def test_resource_attachment_is_durable_idempotent_and_not_teaching_content(tmp_path):
    graph = {'version': 7, 'course': 'Example', 'mode': 'knowledge_graph',
             'topics': [{'node_id': 'a', 'title': 'First'}]}
    path = tmp_path / 'course.json'
    source = {'title': 'A book', 'url': 'https://openlibrary.org/works/OL123W', 'kind': 'book'}
    with patch.object(course, '_load_graph', return_value=graph), patch.object(course, '_path', return_value=path):
        first = course.add_graph_resource('doc', 'chat-12345', 'a', source)
        again = course.add_graph_resource('doc', 'chat-12345', 'a', source)
        assert first['added'] is True and again['added'] is False
        state = json.loads(path.read_text(encoding='utf-8'))
        assert len(state['graph_resources']) == 1
        assert state['graph_resources'][0]['atom_id'] == 'a'
        assert 'A book' not in json.dumps(state['atoms'])
        with pytest.raises(ValueError):
            course.add_graph_resource('doc', 'chat-12345', 'missing', source)
        with pytest.raises(ValueError):
            course.add_graph_resource('doc', 'chat-12345', 'a', {**source, 'url': 'https://openlibrary.org.evil.test/x'})
