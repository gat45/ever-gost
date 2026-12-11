"""CLI integration tests: each step starts a fresh process against a real database."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.db = self.directory / 'personal.sqlite'
        self.guard = self.directory / 'guard'
        self.guard.mkdir()
        self.network_marker = self.directory / 'network-attempted'
        # A subprocess-level guard makes accidental model/source access observable.
        (self.guard / 'sitecustomize.py').write_text(
            'import os, socket\n'
            'from pathlib import Path\n'
            'def blocked(*args, **kwargs):\n'
            '    Path(os.environ["EVERGOST_TEST_NETWORK_MARKER"]).write_text("network attempted")\n'
            '    raise RuntimeError("Network is disabled by the CLI test")\n'
            'socket.create_connection = blocked\n'
            'socket.socket.connect = blocked\n'
            'socket.socket.connect_ex = blocked\n', encoding='utf-8')
        self.env = dict(os.environ, EVERGOST_TEST_NETWORK_MARKER=str(self.network_marker),
                        PYTHONPATH=os.pathsep.join((str(self.guard), str(ROOT))))

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, *args, expected=0, db=None):
        result = subprocess.run([sys.executable, '-m', 'evergost', '--db', str(db or self.db), *args],
                                cwd=ROOT, env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, expected, result.stdout + '\n' + result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse(self.network_marker.exists(), 'This CLI operation attempted network access')
        return json.loads(result.stdout) if result.stdout.strip() else result.stderr

    def conversation_file(self):
        path = self.directory / 'conversation.json'
        path.write_text(json.dumps({'id': 'synthetic-conversation', 'title': 'Synthetic fixture',
            'messages': [{'id': 'a', 'role': 'assistant', 'content': 'This is a draft claim.'},
                         {'id': 'u', 'role': 'user', 'content': 'Vérifie les sources et creuse'}]},
            ensure_ascii=False), encoding='utf-8')
        return path

    def test_import_review_profile_survive_process_restarts(self):
        result = self.call('import', str(self.conversation_file()))
        self.assertEqual(result['analysis_mode'], 'heuristic')
        self.assertEqual(result['conversations'][0]['added_messages'], 2)
        observations = self.call('observations', '--status', 'proposed')
        self.assertEqual({row['rule'] for row in observations}, {'verify_evidence', 'deepen_research'})
        self.assertEqual(self.call('profile')['preferences'], [])
        picked = next(row for row in observations if row['rule'] == 'verify_evidence')
        self.call('review', str(picked['id']), '--accept', '--reason', 'Explicit synthetic approval')
        profile = self.call('profile')
        self.assertEqual([row['rule'] for row in profile['preferences']], ['verify_evidence'])
        self.assertEqual(profile['preferences'][0]['observation_id'], picked['id'])
        repeat = self.call('import', str(self.conversation_file()))
        self.assertEqual(repeat['conversations'][0]['added_messages'], 0)
        self.assertEqual(len(self.call('observations')), 2)
        self.assertEqual(len(self.call('observations', '--status', 'accepted')), 1)
        self.assertGreater(self.db.stat().st_size, 0)

    def test_memory_round_trip_and_forget(self):
        remembered = self.call('remember', 'Measured memory footprint', '--source', 'synthetic:measurement',
                               '--scope', 'project:demo', '--status', 'observed')
        self.assertEqual(self.call('recall', 'footprint'), [])
        found = self.call('recall', 'footprint', '--scope', 'project:demo')
        self.assertEqual(found[0]['id'], remembered['id'])
        self.assertEqual(found[0]['source'], 'synthetic:measurement')
        self.assertTrue(self.call('forget', '--memory', str(remembered['id']))['deleted'])
        self.assertEqual(self.call('recall', 'footprint', '--scope', 'project:demo'), [])

    def test_offline_preview_cancel_and_resume_never_call_model_or_network(self):
        preview = self.call('run', 'Study memory methods', '--offline', '--source',
                            'https://arxiv.org/abs/2304.03442', '--model', 'nonexistent-test-model')
        self.assertEqual(preview['calls_used'], 0)
        self.assertEqual(preview['state'], 'planned')
        self.assertIn('Preview only', preview['note'])
        run_id = preview['run_id']
        self.assertEqual(self.call('runs')[0]['id'], run_id)
        self.assertEqual(self.call('runs', '--id', run_id)['sources'], [])
        cancelled = self.call('cancel', run_id)
        self.assertEqual(cancelled['state'], 'cancelled')
        resumed = self.call('resume', run_id)
        self.assertEqual(resumed['state'], 'cancelled')
        self.assertEqual(resumed['calls_used'], 0)

    def test_backup_is_independent_and_refuses_overwrite(self):
        memory = self.call('remember', 'Backup fixture', '--source', 'synthetic:backup')
        path = self.directory / 'backup.sqlite'
        self.assertEqual(self.call('backup', str(path))['backup'], str(path.resolve()))
        self.call('forget', '--memory', str(memory['id']))
        self.assertEqual(self.call('recall', 'fixture'), [])
        restored = self.call('recall', 'fixture', db=path)
        self.assertEqual(restored[0]['source'], 'synthetic:backup')
        self.call('backup', str(path), expected=2)
        self.assertEqual(len(self.call('recall', 'fixture', db=path)), 1)

    def test_purge_removes_records_and_derived_runs(self):
        self.call('import', str(self.conversation_file()))
        self.call('run', 'Synthetic study', '--offline')
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute('CREATE TABLE memory(content TEXT)')
            connection.execute("INSERT INTO memory VALUES('Legacy synthetic text')")
        result = self.call('purge')
        self.assertGreater(result['purged_tables'], 0)
        self.assertTrue(all(value == 0 for value in self.call('init')['counts'].values()))
        self.assertEqual(self.call('profile')['preferences'], [])
        self.assertEqual(self.call('runs'), [])
        with closing(sqlite3.connect(self.db)) as connection, connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM memory').fetchone()[0], 0)

    def test_review_keeps_scoped_preference_local(self):
        proposed = self.call('observe', '--rule', 'verify_evidence', '--context', 'Synthetic context',
                             '--correction', 'Verify this example', '--source', 'synthetic:local',
                             '--scope', 'conversation:temporary')
        ident = str(proposed['ids'][0])
        self.call('review', ident, '--accept')
        self.assertEqual(self.call('profile')['preferences'], [])
        self.assertEqual(len(self.call('profile', '--scope', 'conversation:temporary')['preferences']), 1)
        self.call('review', ident, '--reject')
        self.assertEqual(self.call('profile', '--scope', 'conversation:temporary')['preferences'], [])

    def test_forget_conversation_cascades_through_preferences_and_runs(self):
        self.call('import', str(self.conversation_file()))
        obs = self.call('observations')[0]
        self.call('review', str(obs['id']), '--accept')
        self.call('run', 'Inspect sources', '--offline')
        result = self.call('forget', '--conversation', 'synthetic-conversation')
        self.assertEqual(result['conversations'], 1)
        self.assertEqual(self.call('observations'), [])
        self.assertEqual(self.call('profile')['preferences'], [])
        self.assertEqual(self.call('runs'), [])

    def test_invalid_inputs_exit_two_without_tracebacks_or_mutating_memory(self):
        self.call('remember', 'Existing fixture', '--source', 'synthetic:existing')
        before = self.call('init')['counts']
        invalid = self.directory / 'invalid.json'
        invalid.write_text('{"messages":[{"role":"unknown","content":"wrong"}]}', encoding='utf-8')
        self.call('import', str(invalid), expected=2)
        self.call('recall', 'fixture', '--limit', '0', expected=2)
        self.call('review', '999', '--accept', expected=2)
        self.call('review', '999', '--accept', '--reject', expected=2)
        self.call('remember', 'Missing required source', expected=2)
        self.call('run', 'Invalid budget', '--offline', '--max-calls', '0', expected=2)
        self.assertEqual(self.call('init')['counts'], before)


if __name__ == '__main__':
    unittest.main()
