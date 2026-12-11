"""Synthetic integration tests, not measurements of personal fidelity."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evergost.bundles import SCHEMA, import_bundle
from evergost.memory import Store
from evergost.reactions import prepare_reaction
from evergost.workflow import Runner


def record(ident="a", **changes):
    row = {"id": ident, "subject": "fixture:memory-capacity", "content": "Fixture device has 12 units of memory",
           "source": "fixture:original-user-message", "scope": "project:fixture",
           "status": "USER_OBSERVATION", "source_origin": "direct_user", "observed_at": None,
           "metadata": {"environment": {"device": "synthetic desktop"}, "limitations": ["Not a benchmark"]},
           "supersedes": None, "conflicts_with": []}
    row.update(changes)
    return row


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def write(self, records, name="bundle.json"):
        path = self.directory / name
        path.write_text(json.dumps({"schema": SCHEMA, "bundle_id": "synthetic-evidence", "records": records}), encoding="utf-8")
        return path

    def test_scoped_retrieval_preserves_full_provenance(self):
        desktop = record()
        laptop = record("b", content="Different device has 8 units of memory", scope="project:other")
        global_row = record("c", content="Shared method: verify memory measurements", scope="global")
        result = import_bundle(self.store, self.write([desktop, laptop, global_row]))
        self.assertEqual(result["memories_added"], 3)
        matches = self.store.recall("memory", "project:fixture", limit=10)
        values = [json.loads(row["content"]) for row in matches]
        self.assertIn(desktop, values)
        self.assertIn(global_row, values)
        self.assertNotIn(laptop, values)
        self.assertEqual(len(self.store.recall("memory", "global")), 1)
        self.assertEqual(values[0]["observed_at"], None)

    def test_reimport_from_moved_file_is_idempotent(self):
        import_bundle(self.store, self.write([record()]))
        before = self.store.profile()["version"]
        again = import_bundle(self.store, self.write([record()], "moved.json"))
        self.assertEqual(again["memories_added"], 0)
        self.assertEqual(self.store.stats()["memories"], 1)
        self.assertEqual(self.store.profile()["version"], before)

    def test_same_id_cannot_be_silently_rewritten(self):
        import_bundle(self.store, self.write([record()]))
        before = self.store.stats()
        with self.assertRaisesRegex(ValueError, "immutable"):
            import_bundle(self.store, self.write([record("new"), record(content="Changed result")]))
        self.assertEqual(self.store.stats(), before)
        self.assertEqual(json.loads(self.store.recall("memory", "project:fixture")[0]["content"]), record())

    def test_invalid_last_record_leaves_batch_untouched(self):
        for invalid in [record("bad", scope="*"), record("bad", scope=None),
                        record("bad", status="ACCEPTED"), record("bad", observed_at="2026-02-30"),
                        record("bad", source=""), record("bad", source_origin="unknown")]:
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    import_bundle(self.store, self.write([record(), invalid]))
                self.assertEqual(self.store.stats()["memories"], 0)

    def test_unresolved_conflicts_are_retained_without_newest_wins(self):
        a = record(conflicts_with=["b"], observed_at="2026-01-01")
        b = record("b", content="Fixture memory measured with another definition: 13 units",
                   conflicts_with=["a"], observed_at="2026-02-01")
        result = import_bundle(self.store, self.write([a, b]))
        self.assertEqual(result["conflict_records"], 2)
        self.assertEqual(len(self.store.recall("memory", "project:fixture")), 2)
        self.assertEqual(result["archived_in_bundle"], 0)

    def test_explicit_correction_archives_history_and_invalidates_run(self):
        a = record(content="Obsoletecapacity", observed_at="2026-01-01")
        b = record("b", content="Correctedcapacity", supersedes="a", observed_at="2026-01-02")
        import_bundle(self.store, self.write([a]))
        Runner(self.store).start("Fixture investigation", "project:fixture", offline=True)
        result = import_bundle(self.store, self.write([b]))
        self.assertEqual(result["newly_archived"], 1)
        self.assertEqual(self.store.stats()["memories"], 2)
        self.assertEqual(self.store.recall("Obsoletecapacity", "project:fixture"), [])
        self.assertEqual(len(self.store.recall("Correctedcapacity", "project:fixture")), 1)
        self.assertEqual(Runner(self.store).list(), [])
        import_bundle(self.store, self.write([a, b]))
        self.assertEqual(self.store.recall("Obsoletecapacity", "project:fixture"), [])

    def test_invalid_correction_never_hides_prior_record(self):
        import_bundle(self.store, self.write([record(observed_at="2026-01-01")]))
        for row in [record("b", supersedes="a", scope="project:other", observed_at="2026-01-02"),
                    record("b", supersedes="a", subject="different", observed_at="2026-01-02"),
                    record("b", supersedes="a", status="HYPOTHESIS", observed_at="2026-01-02"),
                    record("b", supersedes="a", observed_at="2025-12-01")]:
            with self.assertRaises(ValueError):
                import_bundle(self.store, self.write([row]))
            self.assertEqual(len(self.store.recall("memory", "project:fixture")), 1)

    def test_cycles_and_unknown_references_rejected_atomically(self):
        for records in [[record(supersedes="b"), record("b", supersedes="a")],
                        [record(supersedes="a")], [record(supersedes="missing")],
                        [record(conflicts_with=["missing"])], [record(conflicts_with=["a"])]]:
            with self.assertRaises(ValueError):
                import_bundle(self.store, self.write(records))
            self.assertEqual(self.store.stats()["memories"], 0)

    def test_summary_never_creates_preference_or_goal(self):
        summary = record(status="ASSISTANT_SUMMARY", source_origin="user_supplied_summary",
                         metadata={"kind": "proposed_preference", "review_state": "proposed"})
        result = import_bundle(self.store, self.write([summary]))
        self.assertEqual(result["accepted_preferences_added"], 0)
        self.assertEqual(self.store.observations(), [])
        self.assertEqual(self.store.profile("project:fixture")["preferences"], [])
        self.assertIsNone(self.store.get_project_brief("project:fixture"))
        request = prepare_reaction(self.store, "memory", "project:fixture")
        memory = next(r for r in request["evidence"] if r["kind"] == "memory")
        self.assertEqual(memory["status"], "ASSISTANT_SUMMARY")
        generic = prepare_reaction(self.store, "memory", "project:fixture", personalized=False)
        self.assertEqual(len(generic["evidence"]), 1)

    def test_evidence_label_promotion_from_summary_is_rejected(self):
        for status in ("CODE_CONFIRMED", "DOC_CONFIRMED", "REPRODUCED"):
            with self.assertRaises(ValueError):
                import_bundle(self.store, self.write([record(status=status, source_origin="user_supplied_summary")]))
        self.assertEqual(self.store.stats()["memories"], 0)

    def test_unknown_and_negative_results_preserve_status(self):
        import_bundle(self.store, self.write([record(status="OPEN"), record("b", status="FALSIFIED")]))
        self.assertEqual({row["status"] for row in self.store.recall("memory", "project:fixture")}, {"OPEN", "FALSIFIED"})

    def test_duplicate_keys_nonfinite_and_oversize_are_rejected(self):
        path = self.directory / "invalid.json"
        for text in ['{"schema":1,"schema":2}', '{"schema":NaN}',
                     json.dumps({"schema": SCHEMA, "bundle_id": "x", "records": [record(content="x"*6001)]})]:
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                import_bundle(self.store, path)
        self.assertEqual(self.store.stats()["memories"], 0)

    def test_omission_is_not_deletion_and_forget_is_explicit(self):
        import_bundle(self.store, self.write([record(), record("b", scope="project:other")]))
        import_bundle(self.store, self.write([record()]))
        self.assertEqual(self.store.stats()["memories"], 2)
        item = self.store.recall("memory", "project:fixture")[0]
        self.assertTrue(self.store.forget_memory(item["id"]))
        self.assertEqual(self.store.recall("memory", "project:fixture"), [])
        self.assertEqual(len(self.store.recall("memory", "project:other")), 1)

    def test_cli_import_and_recall_survive_restart(self):
        root = Path(__file__).resolve().parents[1]
        db = self.directory / "real.sqlite"
        env = dict(os.environ)
        for key in ("EVERGOST_API_KEY", "EVERGOST_MODEL", "EVERGOST_BASE_URL"):
            env.pop(key, None)
        def call(*args):
            output = subprocess.run([sys.executable, "-m", "evergost", "--db", str(db), *args],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(output.returncode, 0, output.stderr)
            return json.loads(output.stdout)
        self.assertEqual(call("import-bundle", str(self.write([record()])))["memories_added"], 1)
        self.assertEqual(len(call("recall", "memory", "--scope", "project:fixture")), 1)
        self.assertEqual(call("profile")["preferences"], [])
        self.assertEqual(call("recall", "memory", "--scope", "project:other"), [])


if __name__ == "__main__":
    unittest.main()
