import sqlite3
import tempfile
import unittest
from pathlib import Path

from evergost.memory import Store


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'memory.sqlite'
        self.store = Store(self.path)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def observation(self, **overrides):
        value = {'rule': 'verify_evidence', 'context': 'A proposed result',
                 'correction': 'Check the measurements', 'source': 'synthetic:1'}
        value.update(overrides)
        return value

    def conversation(self):
        return {'id': 'conversation-a', 'title': 'Synthetic', 'source': 'fixture:conversation',
                'messages': [{'id': 'u1', 'role': 'user', 'content': 'Measure the memory footprint'},
                             {'id': 'a1', 'role': 'assistant', 'content': 'Unverified claim about speed'}]}

    def test_persistent_deduplicated_memory_with_provenance(self):
        ident = self.store.add_memory('Mesurer la mémoire', 'synthetic:source')
        self.assertEqual(self.store.add_memory('Mesurer la mémoire', 'synthetic:source'), ident)
        self.store.close()
        self.store = Store(self.path)
        found = self.store.recall('memoire')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['source'], 'synthetic:source')
        self.assertEqual(found[0]['status'], 'observed')

    def test_recall_scope_isolation_and_limit_validation(self):
        self.store.add_memory('Memory global', 'synthetic:g')
        self.store.add_memory('Memory project a', 'synthetic:a', scope='project:a')
        self.store.add_memory('Memory project b', 'synthetic:b', scope='project:b')
        self.assertEqual(len(self.store.recall('memory', 'project:a')), 2)
        self.assertEqual(len(self.store.recall('memory')), 1)
        self.assertEqual(self.store.recall('   '), [])
        for limit in (0, -1, 101, True):
            with self.assertRaises(ValueError):
                self.store.recall('memory', limit=limit)

    def test_import_only_user_statements_are_retrievable_facts(self):
        result = self.store.import_conversation(self.conversation())
        self.assertEqual(result['added_messages'], 2)
        self.assertEqual(self.store.stats()['messages'], 2)
        self.assertEqual(self.store.stats()['memories'], 1)
        self.assertEqual(self.store.recall('Unverified'), [])
        self.assertEqual(self.store.recall('footprint')[0]['status'], 'user_statement')
        result = self.store.import_conversation(self.conversation())
        self.assertEqual(result['added_messages'], 0)
        self.assertEqual(result['skipped_messages'], 2)

    def test_invalid_conversation_is_atomic(self):
        invalid = self.conversation()
        invalid['messages'].append({'id': 'u2', 'role': 'unknown', 'content': 'Bad'})
        with self.assertRaises(ValueError):
            self.store.import_conversation(invalid)
        self.assertEqual(self.store.stats()['messages'], 0)
        self.assertEqual(self.store.stats()['conversations'], 0)

    def test_duplicate_observation_does_not_inflate_evidence(self):
        ident = self.store.add_observations([self.observation()])[0]
        repeated = self.observation(reason='A different generated explanation')
        self.assertEqual(self.store.add_observations([repeated]), [ident])
        self.assertEqual(self.store.stats()['observations'], 1)
        self.assertEqual(self.store.active_preferences(), [])

    def test_claimed_accepted_input_remains_proposed(self):
        self.store.add_observations([self.observation(status='accepted')])
        self.assertEqual(self.store.observations()[0]['status'], 'proposed')
        self.assertEqual(self.store.active_preferences(), [])

    def test_observation_batch_rollback(self):
        with self.assertRaises(ValueError):
            self.store.add_observations([self.observation(), self.observation(rule='')])
        self.assertEqual(self.store.stats()['observations'], 0)

    def test_explicit_approval_enables_one_provenanced_preference(self):
        ident = self.store.add_observations([self.observation()])[0]
        before = self.store.profile()['version']
        self.store.review_observation(ident, True, reason='Manual confirmation')
        profile = self.store.profile()
        self.assertGreater(profile['version'], before)
        self.assertEqual(profile['preferences'][0]['rule'], 'verify_evidence')
        self.assertEqual(profile['preferences'][0]['source'], 'synthetic:1')
        self.assertEqual(profile['preferences'][0]['observation_id'], ident)

    def test_rejecting_inference_is_not_confirming_opposite_preference(self):
        ident = self.store.add_observations([self.observation()])[0]
        self.store.review_observation(ident, True)
        rejected = self.store.add_observations([self.observation(source='synthetic:2', polarity='oppose')])[0]
        self.store.review_observation(rejected, False)
        self.assertEqual(len(self.store.active_preferences()), 1)

    def test_confirmed_opposition_overrides_global_only_in_same_scope(self):
        ident = self.store.add_observations([self.observation()])[0]
        self.store.review_observation(ident, True)
        opposite = self.store.add_observations([self.observation(source='synthetic:2', polarity='oppose')])[0]
        self.store.review_observation(opposite, True, scope='voice')
        self.assertEqual(self.store.active_preferences('voice'), [])
        self.assertEqual(len(self.store.active_preferences('global')), 1)
        self.assertEqual(len(self.store.active_preferences('coding')), 1)

    def test_latest_opinion_wins_and_rejection_can_revoke_its_evidence(self):
        positive = self.store.add_observations([self.observation()])[0]
        negative = self.store.add_observations([self.observation(source='synthetic:later', polarity='oppose')])[0]
        self.store.review_observation(positive, True)
        self.store.review_observation(negative, True)
        self.assertEqual(self.store.active_preferences(), [])
        self.store.review_observation(positive, True)
        self.assertEqual(len(self.store.active_preferences()), 1)
        self.store.review_observation(positive, False)
        self.assertEqual(self.store.active_preferences(), [])

    def test_forget_conversation_erases_feedback_and_derived_runs(self):
        self.store.import_conversation(self.conversation())
        ident = self.store.add_observations([self.observation(conversation_id='conversation-a', message_id='u1')])[0]
        self.store.review_observation(ident, True)
        self.store.db.execute('CREATE TABLE eg_runs(id INTEGER, data_json TEXT)')
        self.store.db.execute('INSERT INTO eg_runs VALUES(1,?)', ('copied private text',))
        self.store.db.commit()
        result = self.store.forget_conversation('conversation-a')
        self.assertEqual(result['runs'], 1)
        self.assertEqual(self.store.stats(), dict.fromkeys(('conversations', 'messages', 'memories', 'observations', 'reviews'), 0))
        self.assertEqual(self.store.profile()['preferences'], [])
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM eg_runs').fetchone()[0], 0)

    def test_branch_replacement_removes_old_derived_preference(self):
        conversation = self.conversation()
        self.store.import_conversation(conversation)
        obs = self.store.add_observations([self.observation(conversation_id='conversation-a', message_id='u1')])[0]
        self.store.review_observation(obs, True)
        conversation['messages'][0] = {'id': 'u2', 'role': 'user', 'content': 'A different branch'}
        result = self.store.import_conversation(conversation)
        self.assertEqual(result['removed_messages'], 1)
        self.assertEqual(self.store.active_preferences(), [])
        self.assertEqual(self.store.recall('footprint'), [])

    def test_editing_assistant_context_invalidates_derived_observations(self):
        conversation = self.conversation()
        self.store.import_conversation(conversation)
        obs = self.store.add_observations([self.observation(conversation_id='conversation-a', message_id='u1')])[0]
        self.store.review_observation(obs, True)
        conversation['messages'][1]['content'] = 'Corrected context'
        self.store.import_conversation(conversation)
        self.assertEqual(self.store.active_preferences(), [])
        self.assertEqual(self.store.stats()['observations'], 0)

    def test_backup_and_restore_without_overwrite(self):
        self.store.add_memory('Persistent sample', 'synthetic:backup')
        path = Path(self.tmp.name) / 'backup.sqlite'
        self.store.backup(path)
        with Store(path) as restored:
            self.assertEqual(restored.stats()['memories'], 1)
            self.assertEqual(restored.recall('sample')[0]['source'], 'synthetic:backup')
        with self.assertRaises(FileExistsError):
            self.store.backup(path)

    def test_legacy_tables_preserved_but_never_confirmed_automatically(self):
        self.store.db.execute('CREATE TABLE feedback(rule TEXT, accepted INTEGER)')
        self.store.db.execute("INSERT INTO feedback VALUES('legacy_rule',1)")
        self.store.db.commit()
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0], 1)
        self.assertEqual(self.store.active_preferences(), [])

    def test_purge_removes_legacy_and_new_data(self):
        self.store.add_memory('A private sample', 'synthetic:purge')
        self.store.db.execute('CREATE TABLE memory(content TEXT)')
        self.store.db.execute("INSERT INTO memory VALUES('Legacy private sample')")
        self.store.db.commit()
        self.store.purge()
        self.assertEqual(self.store.stats()['memories'], 0)
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM memory').fetchone()[0], 0)
        self.assertEqual(self.store.profile()['preferences'], [])

    def test_invalid_review_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.review_observation(123, 'yes')
        with self.assertRaises(KeyError):
            self.store.review_observation(123, True)

    def test_review_preserves_temporary_scope_unless_explicitly_promoted(self):
        ident = self.store.add_observations([self.observation(scope='conversation:temporary')])[0]
        self.store.review_observation(ident, True)
        self.assertEqual(self.store.active_preferences(), [])
        self.assertEqual(len(self.store.active_preferences('conversation:temporary')), 1)
        self.store.review_observation(ident, True, scope='global')
        self.assertEqual(len(self.store.active_preferences()), 1)


if __name__ == '__main__':
    unittest.main()
