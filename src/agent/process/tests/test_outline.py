import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'gen_graph'),
                str(Path(__file__).resolve().parents[3] / 'backend' / 'server')]

from tutor import agent_tools


class OutlineTest(unittest.TestCase):
    def test_only_names_are_queried_and_personalized_chapters_are_used(self):
        queries = []
        topics = [{'node_id': 'a1', 'title': 'First', 'topic': 'Unit 1'},
                  {'node_id': 'a2', 'title': 'Second', 'topic': 'Unit 2'}]

        class Session:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def run(self, query, **params):
                queries.append((query, params))
                if len(queries) == 1:
                    return SimpleNamespace(single=lambda: {'version': 3, 'course': 'Example', 'mode': 'linear'})
                return topics

        document_id, chat_id = 'a' * 64, 'chat-12345'
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / '.agent_chats' / chat_id / 'documents' / document_id / 'course.json'
            state_path.parent.mkdir(parents=True)
            state_path.write_text(json.dumps({'onboarding': {'status': 'complete', 'plan': {
                'chapters': [{'title': 'My plan', 'atom_ids': ['a2', 'missing', 'a1']}]}}}), encoding='utf-8')
            fake_store = SimpleNamespace(open_session=Session)
            with patch.object(agent_tools, '_PROJECT_ROOT', Path(directory)), \
                 patch.dict(sys.modules, {'knowledge_graph.stages.stage_08_review_publish.neo4j_store': fake_store}):
                outline = agent_tools.load_outline(document_id, chat_id)

        self.assertEqual(outline['topics'], topics)
        self.assertEqual(outline['chapters'], [{'title': 'My plan', 'atom_ids': ['a2', 'a1']}])
        self.assertEqual(len(queries), 2)
        self.assertEqual(queries[0][1], {'source_id': document_id})
        self.assertEqual(queries[1][1], {'version': 3})
        self.assertNotIn('learning_objective', queries[1][0])
        self.assertNotIn('PREREQUISITE_OF', queries[1][0])


if __name__ == '__main__':
    unittest.main()
