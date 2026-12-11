"""Regression tests for the original public script entry points."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

import agent
import ever_gost
import feedback
from tests.test_llm import endpoint


ROOT = Path(__file__).resolve().parents[1]


class LegacyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "legacy.sqlite"

    def run_cli(self, filename, *args):
        return subprocess.run([sys.executable, str(ROOT / filename), "--db", str(self.db_path), *args],
                              cwd=ROOT, text=True, capture_output=True, timeout=10)

    def test_policy_cli_applies_its_filter(self):
        db = feedback.connect(self.db_path)
        self.addCleanup(db.close)
        for index in range(3):
            feedback.learn(db, "enough_support", "context", "correction", True, str(index))
        feedback.learn(db, "one_example_only", "context", "correction", True, "single")
        result = self.run_cli("feedback.py", "policy")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(), ["enough_support"])
        result = self.run_cli("feedback.py", "policy", "--minimum-support", "1", "--threshold", "0.6")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(result.stdout.splitlines()), {"enough_support", "one_example_only"})

    def test_repeated_event_does_not_inflate_support(self):
        db = feedback.connect(self.db_path)
        self.addCleanup(db.close)
        for _ in range(5):
            feedback.learn(db, "verify", "context", "correction", True, "same-event")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0], 1)
        self.assertEqual(feedback.preferences(db)[0]["support"], 1)
        self.assertEqual(feedback.policy(db), [])
        # A previous version may already have written duplicates. Retain the data
        # while avoiding their use as independent evidence.
        with db:
            db.execute("INSERT INTO feedback(rule,context,correction,accepted,source) VALUES(?,?,?,?,?)",
                       ("verify", "context", "correction", 1, "same-event"))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0], 2)
        self.assertEqual(feedback.preferences(db)[0]["support"], 1)

    def test_feedback_requires_boolean_or_binary_integer(self):
        db = feedback.connect(self.db_path)
        self.addCleanup(db.close)
        for value in [2, -1, 1.0, "1", "False", None, [], {}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                feedback.learn(db, "r", "c", "fix", value, "s")
        for value in [True, 1, False, 0]:
            feedback.learn(db, "r", "c", "fix", value, "s")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0], 2)

    def test_feedback_requires_nonempty_strings(self):
        db = feedback.connect(self.db_path)
        self.addCleanup(db.close)
        for position in range(4):
            for value in [None, "", "  ", 3, []]:
                fields = ["rule", "context", "correction", "source"]
                fields[position] = value
                with self.subTest(position=position, value=value), self.assertRaises(ValueError):
                    feedback.learn(db, fields[0], fields[1], fields[2], True, fields[3])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0], 0)

    def test_search_reads_decisions_and_normalizes_accents(self):
        db = ever_gost.connect(self.db_path)
        self.addCleanup(db.close)
        with db:
            db.execute("INSERT INTO memory(context,decision,source) VALUES(?,?,?)",
                       ("Exécution", "Mesure validée", "fixture"))
        self.assertEqual(len(ever_gost.recall(db, "validee")), 1)
        self.assertEqual(len(ever_gost.recall(db, "EXECUTION")), 1)
        self.assertEqual(ever_gost.recall(db, ""), [])
        for limit in [True, 0, -1, 1001, "5", None]:
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                ever_gost.recall(db, "mesure", limit)

    @unittest.skipIf(os.name == "nt", "POSIX file permission assertion")
    def test_new_database_permissions(self):
        for module in (ever_gost, feedback):
            path = Path(self.temp.name) / (module.__name__ + ".sqlite")
            module.connect(path).close()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_legacy_analyzer_keeps_compatibility_and_new_meaning(self):
        records = agent.analyze([{"role": "user", "content": "Ne code pas"}])
        self.assertEqual(records[0]["rule"], "execute_requested")
        self.assertEqual(records[0]["polarity"], "oppose")
        self.assertEqual(records[0]["status"], "unconfirmed")
        self.assertEqual(records[0]["source"], "message:0")
        self.assertEqual(agent.analyze([{"role": "user", "content": "Stop"}]), [])
        self.assertEqual(agent.analyze([{"role": "assistant", "content": "Code"}]), [])

    def test_legacy_inference_uses_local_http_client(self):
        with endpoint() as (url, received):
            result = agent.infer([{"role": "user", "content": "test"}], urlsplit(url).port, model="fixture")
        self.assertEqual(result, "Réponse locale")
        self.assertEqual(received[0]["body"]["model"], "fixture")
        for port in [True, "8080", 0, 65536]:
            with self.subTest(port=port), self.assertRaises(ValueError):
                agent.infer([], port)

    def test_cli_errors_do_not_emit_tracebacks(self):
        result = self.run_cli("agent.py", "plan", "question", "--port", "0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Invalid port", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        result = self.run_cli("ever_gost.py", "recall", "query", "--limit", "-1")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)
        result = self.run_cli("feedback.py", "policy", "--threshold", "nan")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_legacy_dry_run_and_json_analysis(self):
        result = self.run_cli("agent.py", "plan", "question", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 2)
        path = Path(self.temp.name) / "conversation.json"
        path.write_text(json.dumps([{"role": "user", "content": "Vérifie"}]), encoding="utf-8")
        result = self.run_cli("agent.py", "analyze", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]["rule"], "verify_evidence")


if __name__ == "__main__":
    unittest.main()
