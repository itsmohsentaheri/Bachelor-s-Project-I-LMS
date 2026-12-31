import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'src' / 'backend' / 'server'))
sys.path.insert(0, str(ROOT / 'src' / 'agent'))
sys.path.insert(0, str(ROOT / 'src' / 'agent' / 'gen_graph'))

from tutor import resource_discovery


def test_enrich_atoms_shares_chapter_results_and_handles_unavailable_search(monkeypatch):
    calls = []
    def discover(outline):
        calls.append(outline)
        if outline['course'] == 'Offline':
            raise RuntimeError('offline')
        return {'sources': [{'title': outline['course'], 'url': 'https://example.com/resource'}]}

    monkeypatch.setattr(resource_discovery, 'discover', discover)
    atoms = [{'temp_id': 'a', 'title': 'Variables', 'root': 'Algebra'},
             {'temp_id': 'b', 'title': 'Equations', 'root': 'Algebra'},
             {'temp_id': 'c', 'title': 'Unavailable', 'root': 'Offline'}]
    assert resource_discovery.enrich_atoms(atoms) == atoms
    assert atoms[0]['related_resources'][0]['title'] == 'Algebra'
    assert atoms[1]['related_resources'] == atoms[0]['related_resources']
    assert atoms[2]['related_resources'] == []
    assert len(calls) == 2
    assert {topic['title'] for topic in next(call for call in calls if call['course'] == 'Algebra')['topics']} == {'Variables', 'Equations'}


def test_discovery_uses_real_results_and_persian_summary(monkeypatch):
    prompts = []
    def complete(system, user, limit):
        prompts.append(json.loads(user))
        if len(prompts) == 1:
            assert 'broad terms' in system
            assert 'synonyms' in system
            return '{"search_query":"calculus"}'
        return json.dumps({'summary': 'منابعی برای یادگیری بیشتر', 'recommendations': [
            {'id': 'book-1', 'level': 'next', 'reason': 'برای مطالعه پیشرفته', 'atom_id': 'atom-1'},
            {'id': 'invented', 'level': 'same', 'reason': 'ignored'},
        ]}, ensure_ascii=False)

    def search(url, params):
        assert params.get('q', params.get('srsearch')) == 'calculus'
        if 'openlibrary' in url:
            return {'docs': [{'key': '/works/OL123W', 'title': 'Calculus', 'author_name': ['An author']},
                             {'key': '//evil.test', 'title': 'Invalid'}]}
        return {'query': {'search': [{'title': 'Derivative', 'snippet': '<span>Rate</span> of change'}]}}

    monkeypatch.setattr(resource_discovery, '_complete', complete)
    monkeypatch.setattr(resource_discovery, '_search', search)
    result = resource_discovery.discover({'course': 'حساب دیفرانسیل', 'topics': [{'node_id': 'atom-1', 'title': 'مشتق', 'content': 'private text'}]})
    assert result['summary'] == 'منابعی برای یادگیری بیشتر'
    assert len(result['sources']) == 2
    assert result['sources'][0]['url'] == 'https://openlibrary.org/works/OL123W'
    assert result['sources'][0]['level'] == 'next'
    assert result['sources'][0]['atom_id'] == 'atom-1'
    assert result['atoms'] == [{'node_id': 'atom-1', 'title': 'مشتق'}]
    assert result['sources'][1]['detail'] == 'Rate of change'
    assert 'private text' not in json.dumps(prompts, ensure_ascii=False)


def test_discovery_reports_search_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError('offline')
    monkeypatch.setattr(resource_discovery, '_complete', fail)
    monkeypatch.setattr(resource_discovery, '_search', fail)
    with pytest.raises(RuntimeError, match='unavailable'):
        resource_discovery.discover({'course': 'Calculus', 'topics': []})


def test_discovery_keeps_results_when_agent_fails(monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError('model unavailable')
    monkeypatch.setattr(resource_discovery, '_complete', fail)
    monkeypatch.setattr(resource_discovery, '_search', lambda url, params: {'docs': [{'key': '/works/OL42W', 'title': 'A book'}]} if 'openlibrary' in url else {})
    result = resource_discovery.discover({'course': 'Math', 'topics': []})
    assert result['summary'] == ''
    assert result['sources'][0]['title'] == 'A book'


def test_saved_discovery_reuses_and_replaces_results(tmp_path, monkeypatch):
    monkeypatch.setenv('BACHELOR_PROJECT_DIR', str(tmp_path))
    calls = []
    def discover(outline):
        calls.append(outline)
        return {'sources': [{'title': f'Result {len(calls)}'}], 'atoms': []}
    monkeypatch.setattr(resource_discovery, 'discover', discover)
    document_id = 'a' * 64
    load = lambda: {'course': 'Math'}
    first = resource_discovery.load_or_discover(document_id, 'chat-12345', load)
    assert resource_discovery.load_or_discover(document_id, 'chat-12345', lambda: pytest.fail('loaded outline again')) == first
    assert len(calls) == 1
    second = resource_discovery.load_or_discover(document_id, 'chat-12345', load, force=True)
    assert second != first
    assert resource_discovery.load_or_discover(document_id, 'chat-12345', load) == second
    assert resource_discovery.load_or_discover(document_id, 'chat-67890', load) != second
    assert resource_discovery.load_or_discover('b' * 64, 'chat-12345', load) != second

    def fail(outline):
        raise RuntimeError('offline')
    monkeypatch.setattr(resource_discovery, 'discover', fail)
    with pytest.raises(RuntimeError, match='offline'):
        resource_discovery.load_or_discover(document_id, 'chat-12345', load, force=True)
    assert resource_discovery.load_or_discover(document_id, 'chat-12345', load) == second
