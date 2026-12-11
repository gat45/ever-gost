import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from evergost.importers import import_markdown, import_memellm_snapshot, load_conversations
from evergost.memory import Store


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, data, name='conversation.json'):
        path = self.directory / name
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def export(self):
        def node(mid, parent, role, content):
            return {'parent': parent, 'message': {'id': mid, 'author': {'role': role},
                    'content': {'parts': [content]}, 'create_time': 1}}
        return {'id': 'conv', 'title': 'Synthetic branch', 'current_node': 'active', 'mapping': {
            'root': {'parent': None, 'message': None},
            'question': node('q', 'root', 'user', 'Question'),
            'other': node('wrong', 'question', 'assistant', 'Inactive answer'),
            'active': node('right', 'question', 'assistant', 'Active answer')}}

    def test_chatgpt_only_active_branch(self):
        conversations = load_conversations(self.save([self.export()]))
        self.assertEqual([m['id'] for m in conversations[0]['messages']], ['q', 'right'])
        self.assertNotIn('Inactive answer', str(conversations))

    def test_chatgpt_ambiguous_branch_requires_current_node(self):
        export = self.export()
        del export['current_node']
        with self.assertRaisesRegex(ValueError, 'current_node'):
            load_conversations(self.save(export))

    def test_chatgpt_cycle_and_missing_parent_rejected(self):
        for parent in ('active', 'missing'):
            export = self.export()
            export['mapping']['question']['parent'] = parent
            with self.assertRaises(ValueError):
                load_conversations(self.save(export))

    def test_simple_messages_receive_stable_ids(self):
        path = self.save([{'role': 'user', 'content': 'Bonjour'}, {'role': 'assistant', 'content': 'Hello'}])
        a = load_conversations(path)
        b = load_conversations(path)
        self.assertEqual(a, b)
        self.assertEqual(a[0]['messages'][0]['id'], 'message-0')
        self.assertEqual(a[0]['source'], str(path.resolve()))

    def test_jsonl_messages_supported(self):
        path = self.directory / 'conversation.jsonl'
        path.write_text('\n'.join(json.dumps(x) for x in [
            {'role': 'user', 'content': 'One'}, {'role': 'assistant', 'content': 'Two'}]), encoding='utf-8')
        self.assertEqual(len(load_conversations(path)[0]['messages']), 2)

    def test_multimodal_only_text_imported(self):
        path = self.save([{'role': 'user', 'content': [
            {'type': 'text', 'text': 'Visible text'}, {'type': 'image', 'image_url': 'private:image'}]}])
        self.assertEqual(load_conversations(path)[0]['messages'][0]['content'], 'Visible text')

    def test_malformed_messages_raise_clear_errors(self):
        for message in ({'role': 'user'}, {'role': 'user', 'content': 42},
                        {'role': 'user', 'content': {'parts': 'wrong'}},
                        {'author': 'wrong', 'content': 'test'}):
            with self.assertRaises(ValueError):
                load_conversations(self.save([message]))

    def test_duplicate_ids_rejected(self):
        path = self.save({'messages': [{'id': 'x', 'role': 'user', 'content': 'a'},
                                      {'id': 'x', 'role': 'user', 'content': 'b'}]})
        with self.assertRaises(ValueError):
            load_conversations(path)

    def test_invalid_json_does_not_touch_store(self):
        path = self.directory / 'bad.json'
        path.write_text('broken', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'invalid JSON'):
            load_conversations(path)

    def test_markdown_preserves_status_and_hash_with_deduplication(self):
        path = self.directory / 'notes.md'
        path.write_text('# Observation\nUSER_OBSERVATION: measured memory.\n\n## Idea\nHYPOTHESIS: possible speed gain.\n', encoding='utf-8')
        with Store(':memory:') as store:
            first = import_markdown(store, path)
            second = import_markdown(store, path)
            self.assertEqual(first['memories_added'], 2)
            self.assertEqual(second['memories_added'], 0)
            match = store.recall('memory')[0]
            self.assertEqual(match['status'], 'USER_OBSERVATION')
            self.assertIn('sha256=', match['source'])
            self.assertEqual(store.recall('gain')[0]['status'], 'HYPOTHESIS')

    def test_markdown_mixed_status_is_not_promoted_to_fact(self):
        path = self.directory / 'mixed.md'
        path.write_text('# Mixed\nREPRODUCED statement plus HYPOTHESIS claim.', encoding='utf-8')
        with Store(':memory:') as store:
            import_markdown(store, path)
            self.assertEqual(store.recall('statement')[0]['status'], 'unverified')

    def test_markdown_batch_validated_before_writes(self):
        (self.directory / 'ok.md').write_text('# Fine\nSample', encoding='utf-8')
        (self.directory / 'bad.md').write_bytes(b'\xff')
        with Store(':memory:') as store:
            with self.assertRaises(UnicodeDecodeError):
                import_markdown(store, self.directory)
            self.assertEqual(store.stats()['memories'], 0)

    def test_changed_markdown_replaces_previous_active_version(self):
        path = self.directory / 'changing.md'
        path.write_text('# Old\nObsolete idea.', encoding='utf-8')
        with Store(':memory:') as store:
            import_markdown(store, path)
            path.write_text('# New\nRevised theory.', encoding='utf-8')
            result = import_markdown(store, path)
            self.assertEqual(result['memories_removed'], 1)
            self.assertEqual(store.recall('Obsolete'), [])
            self.assertEqual(len(store.recall('Revised')), 1)

    def snapshot(self):
        def fact(value, observed, supersedes=None):
            fields = ('Synthetic subject', value, 'synthetic:source', 'HYPOTHESIS', observed, supersedes)
            ident = hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()
            return [ident, *fields]
        old = fact('Obsolete measurement', '2026-01-01')
        new = fact('Revised measurement', '2026-01-02', old[0])
        return {'schema': 1, 'facts': [old, new],
                'relations': [['Synthetic subject', 'measured_with', 'Fixture device', new[0]]]}

    def test_memellm_snapshot_supersession_and_relations(self):
        data = self.snapshot()
        path = self.save(data, 'snapshot.json')
        with Store(':memory:') as store:
            result = import_memellm_snapshot(store, path)
            self.assertEqual(result['archived'], 1)
            self.assertEqual(store.stats()['memories'], 2)
            self.assertEqual(store.recall('Obsolete'), [])
            recalled = store.recall('Revised')[0]
            self.assertEqual(json.loads(recalled['content'])['supersedes'], data['facts'][0][0])
            self.assertEqual(json.loads(recalled['content'])['relations'][0][1], 'measured_with')
            self.assertEqual(import_memellm_snapshot(store, path)['memories_added'], 0)

    def test_memellm_invalid_digest_is_atomic(self):
        data = self.snapshot()
        data['facts'][1][2] = 'Modified without a new digest'
        with Store(':memory:') as store:
            with self.assertRaisesRegex(ValueError, 'digest'):
                import_memellm_snapshot(store, self.save(data))
            self.assertEqual(store.stats()['memories'], 0)

    def test_memellm_missing_relation_target_is_atomic(self):
        data = self.snapshot()
        data['relations'][0][3] = 'missing'
        with Store(':memory:') as store:
            with self.assertRaisesRegex(ValueError, 'unknown fact'):
                import_memellm_snapshot(store, self.save(data))
            self.assertEqual(store.stats()['memories'], 0)

    def test_memellm_hypothesis_cannot_hide_reproduced_fact(self):
        data = self.snapshot()
        data['facts'][0][4] = 'REPRODUCED'
        data['facts'][0][0] = hashlib.sha256(json.dumps(tuple(data['facts'][0][1:]), ensure_ascii=False).encode()).hexdigest()
        data['facts'][1][6] = data['facts'][0][0]
        data['facts'][1][0] = hashlib.sha256(json.dumps(tuple(data['facts'][1][1:]), ensure_ascii=False).encode()).hexdigest()
        data['relations'][0][3] = data['facts'][1][0]
        with Store(':memory:') as store:
            with self.assertRaisesRegex(ValueError, 'weak evidence'):
                import_memellm_snapshot(store, self.save(data))
            self.assertEqual(store.stats()['memories'], 0)

    def test_memellm_compact_date_rejected(self):
        data = self.snapshot()
        data['facts'][0][5] = '20260101'
        with Store(':memory:') as store:
            with self.assertRaisesRegex(ValueError, 'YYYY-MM-DD'):
                import_memellm_snapshot(store, self.save(data))


if __name__ == '__main__':
    unittest.main()
