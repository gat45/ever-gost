"""Synthetic regressions for origin-aware evidence strength."""
import json
import tempfile
import unittest
from pathlib import Path

from evergost.bundles import SCHEMA, import_bundle
from evergost.goals import canonical
from evergost.memory import Store
from evergost.reactions import prepare_reaction


def record(ident, **changes):
    value = {"id": ident, "subject": "Synthetic measurement", "content": "Synthetic evidence " + ident,
             "source": "synthetic:" + ident, "scope": "project:demo", "status": "USER_OBSERVATION",
             "source_origin": "direct_user", "observed_at": None, "metadata": {},
             "supersedes": None, "conflicts_with": []}
    value.update(changes)
    return value


class BundleEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "bundle.json"
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def import_records(self, records):
        self.path.write_text(json.dumps({"schema": SCHEMA, "bundle_id": "synthetic", "records": records}),
                             encoding="utf-8")
        return import_bundle(self.store, self.path)

    def test_assistant_inference_cannot_claim_user_observation(self):
        with self.assertRaisesRegex(ValueError, "Assistant inference"):
            self.import_records([record("first"), record("second", source_origin="assistant_inference")])
        self.assertEqual(self.store.stats()["memories"], 0)
        self.assertEqual(self.store.profile()["version"], 0)

    def test_reported_summary_preserves_its_origin_without_becoming_a_preference(self):
        self.import_records([record("reported", source_origin="user_supplied_summary")])
        row = self.store.recall("Synthetic", "project:demo")[0]
        self.assertEqual(row["status"], "USER_OBSERVATION")
        self.assertEqual(json.loads(row["content"])["source_origin"], "user_supplied_summary")
        self.assertEqual(self.store.profile("project:demo")["preferences"], [])
        self.assertEqual(self.store.observations(), [])

    def test_reported_summary_cannot_suppress_primary_confirmed_evidence(self):
        for status, origin in (("USER_OBSERVATION", "direct_user"), ("CODE_CONFIRMED", "primary_code")):
            with self.subTest(status=status):
                self.store.purge()
                self.import_records([record("first", status=status, source_origin=origin)])
                before = self.store.profile()["version"]
                with self.assertRaisesRegex(ValueError, "Weak evidence"):
                    self.import_records([record("second", source_origin="user_supplied_summary", supersedes="first")])
                self.assertEqual(self.store.profile()["version"], before)
                self.assertEqual(self.store.stats()["memories"], 1)
                self.assertEqual(self.store.recall("Synthetic", "project:demo")[0]["kind"], "semantic")

    def test_primary_correction_still_archives_the_replaced_record(self):
        self.import_records([record("first")])
        result = self.import_records([record("second", supersedes="first")])
        self.assertEqual(result["newly_archived"], 1)
        rows = self.store.recall("Synthetic", "project:demo")
        self.assertEqual([json.loads(row["content"])["id"] for row in rows], ["second"])

    def test_forgetting_a_parent_allows_unchanged_reimport_and_unrelated_append(self):
        successor = record("second", supersedes="first")
        self.import_records([record("first"), successor])
        parent = next(row for row in self.store.db.execute("SELECT id,content FROM eg_memories")
                      if json.loads(row["content"])["id"] == "first")
        self.store.forget_memory(parent["id"])
        result = self.import_records([successor, record("unrelated")])
        self.assertEqual(result["memories_added"], 1)
        self.assertEqual(result["memories_skipped"], 1)
        self.assertEqual(result["archived_in_bundle"], 0)
        self.assertEqual(self.store.stats()["memories"], 2)
        self.assertEqual({json.loads(row["content"])["id"]
                          for row in self.store.recall("Synthetic", "project:demo")},
                         {"second", "unrelated"})
        for field in ("supersedes", "conflicts_with"):
            missing = "first" if field == "supersedes" else ["first"]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unknown record"):
                self.import_records([record("new-link", **{field: missing})])
        self.assertEqual(self.store.stats()["memories"], 2)

    def test_forgetting_a_conflict_target_does_not_restore_it_or_relax_immutable_ids(self):
        conflicted = record("first", conflicts_with=["second"])
        self.import_records([conflicted, record("second")])
        target = next(row for row in self.store.db.execute("SELECT id,content FROM eg_memories")
                      if json.loads(row["content"])["id"] == "second")
        self.store.forget_memory(target["id"])
        result = self.import_records([conflicted, record("unrelated")])
        self.assertEqual(result["memories_added"], 1)
        self.assertEqual(result["memories_skipped"], 1)
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.import_records([dict(conflicted, conflicts_with=["missing"])])
        self.assertEqual(self.store.stats()["memories"], 2)

    def test_oversized_record_rejected_before_it_can_lose_reaction_provenance(self):
        oversized = record("large", content="Synthetic " + "x" * 5990,
                           metadata={"detail": "y" * 7000})
        with self.assertRaisesRegex(ValueError, "8000 bytes"):
            self.import_records([record("first"), oversized])
        self.assertEqual(self.store.stats()["memories"], 0)

    def test_maximum_sized_record_keeps_complete_provenance_in_reaction(self):
        boundary = record("boundary", metadata={"detail": ""})
        remaining = 8000 - len(canonical(boundary).encode("utf-8"))
        boundary["metadata"]["detail"] = "x" * remaining
        self.assertEqual(len(canonical(boundary).encode("utf-8")), 8000)
        self.import_records([boundary])
        request = prepare_reaction(self.store, "Synthetic", scope="project:demo")
        evidence = next(row for row in request["evidence"] if row["kind"] == "memory")
        self.assertFalse(evidence["truncated"])
        self.assertEqual(json.loads(evidence["content"]), boundary)


if __name__ == "__main__":
    unittest.main()
