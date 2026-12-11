"""Synthetic integration regressions for corrections, forgetting and provenance."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from evergost.analysis import analyze
from evergost.memory import Store, _digest
from evergost.reactions import prepare_reaction
from evergost.workflow import Runner


def conversation(ident="synthetic-conversation", source="fixture:combined-export"):
    return {"id": ident, "source": source, "title": "Synthetic conversation",
            "messages": [
                {"id": "assistant-1", "role": "assistant", "content": "A synthetic claim awaits checking.",
                 "created_at": "2026-01-01T10:00:00Z"},
                {"id": "user-1", "role": "user", "content": "Verify the evidence.",
                 "created_at": "2026-01-01T10:01:00Z"}]}


class MemoryContinuityTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def reviewed_conversation(self, data=None):
        data = conversation() if data is None else data
        self.store.import_conversation(data)
        ident = self.store.add_observations(analyze(data))[0]
        self.store.review_observation(ident, True)
        return data, ident

    def memory_rows(self):
        return [dict(row) for row in self.store.db.execute("SELECT * FROM eg_memories ORDER BY id")]

    def test_reorder_invalidates_old_context_and_runs_without_removing_memories(self):
        data, _ = self.reviewed_conversation()
        other = self.store.add_memory("Independent synthetic memory", "fixture:independent")
        before = self.memory_rows()
        version = self.store.profile()["version"]
        runner = Runner(self.store)
        runner.start("Review evidence", offline=True)
        data["messages"].reverse()
        self.store.import_conversation(data)
        self.assertEqual(self.store.observations(), [])
        self.assertEqual(self.store.stats()["reviews"], 0)
        self.assertEqual(runner.list(), [])
        self.assertEqual(self.memory_rows(), before)
        self.assertGreater(self.store.profile()["version"], version)
        proposed = analyze(data)
        self.assertEqual(proposed[0]["context"], "")
        self.store.add_observations(proposed)
        self.assertEqual(self.store.profile()["preferences"], [])
        self.assertEqual(self.store.recall("Independent")[0]["id"], other)

    def test_message_timestamp_correction_updates_provenance_and_invalidates_derivations(self):
        for position in (0, 1):
            with self.subTest(role=position):
                self.store.purge()
                data, _ = self.reviewed_conversation()
                memory = self.memory_rows()[0]
                runner = Runner(self.store)
                runner.start("Review evidence", offline=True)
                data["messages"][position]["created_at"] = "2026-01-02T10:00:00Z"
                self.store.import_conversation(data)
                self.assertEqual(self.store.observations(), [])
                self.assertEqual(self.store.stats()["reviews"], 0)
                self.assertEqual(runner.list(), [])
                saved = self.store.db.execute("SELECT created_at FROM eg_messages WHERE conversation_id=? AND id=?",
                    (data["id"], data["messages"][position]["id"])).fetchone()[0]
                self.assertEqual(saved, "2026-01-02T10:00:00Z")
                self.assertEqual(self.memory_rows()[0], memory)

    def test_source_correction_updates_existing_citation_and_invalidates_derivations(self):
        data, _ = self.reviewed_conversation()
        old = self.memory_rows()[0]
        runner = Runner(self.store)
        runner.start("Review evidence", offline=True)
        data["source"] = "fixture:corrected-export"
        self.store.import_conversation(data)
        self.assertEqual(self.store.observations(), [])
        self.assertEqual(self.store.stats()["reviews"], 0)
        self.assertEqual(runner.list(), [])
        saved = self.memory_rows()[0]
        self.assertTrue(saved["source"].startswith("fixture:corrected-export#"))
        self.assertEqual(saved["id"], old["id"])
        self.assertEqual(saved["created_at"], old["created_at"])
        self.assertEqual(self.store.db.execute("SELECT source FROM eg_conversations WHERE id=?",
                                              (data["id"],)).fetchone()[0], data["source"])

    def test_forget_linked_memory_removes_its_reviews_and_keeps_other_evidence(self):
        data, forgotten_observation = self.reviewed_conversation()
        data["messages"].append({"id": "user-2", "role": "user", "content": "Independent second memory."})
        self.store.import_conversation(data)
        other_observation = self.store.add_observations([{
            "rule": "independent_rule", "context": "Independent synthetic context",
            "correction": "Keep the separate evidence", "source": "fixture:separate",
            "conversation_id": data["id"], "message_id": "user-2"}])[0]
        self.store.review_observation(other_observation, True)
        first, second = self.memory_rows()
        unrelated = self.store.add_memory("Separate project evidence", "fixture:other", scope="project:other")
        runner = Runner(self.store)
        runner.start("Review evidence", offline=True)
        self.assertTrue(self.store.forget_memory(first["id"]))
        self.assertEqual([row["id"] for row in self.store.observations()], [other_observation])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM eg_reviews WHERE observation_id=?",
                                              (forgotten_observation,)).fetchone()[0], 0)
        self.assertEqual([row["rule"] for row in self.store.profile()["preferences"]], ["independent_rule"])
        self.assertEqual(runner.list(), [])
        self.assertEqual(dict(self.store.db.execute("SELECT * FROM eg_memories WHERE id=?", (second["id"],)).fetchone()), second)
        self.assertEqual(self.store.recall("Separate", "project:other")[0]["id"], unrelated)
        request = prepare_reaction(self.store, "Review the report")
        self.assertNotIn("Verify the evidence.", json.dumps(request))
        self.assertIn("Keep the separate evidence", json.dumps(request))

    def test_forgetting_unlinked_memory_does_not_revoke_a_same_named_source(self):
        data, ident = self.reviewed_conversation()
        unrelated = self.store.add_memory("Standalone synthetic note", data["source"])
        self.assertTrue(self.store.forget_memory(unrelated))
        self.assertEqual(self.store.profile()["preferences"][0]["observation_id"], ident)

    def test_new_citations_distinguish_conversations_and_encode_identifier_parts(self):
        conversation_ids = ("project / A&scope=global#é", "project / B&scope=global#é")
        message_id = "shared / message&conversation=wrong#é%"
        for ident in conversation_ids:
            data = conversation(ident)
            data["messages"] = [{"id": message_id, "role": "user", "content": "Synthetic citation evidence."}]
            self.store.import_conversation(data)
        rows = self.store.recall("citation")
        self.assertEqual(len({row["source"] for row in rows}), 2)
        for row in rows:
            fields = parse_qs(urlsplit(row["source"]).fragment, strict_parsing=True)
            self.assertEqual(fields, {"conversation": [row["conversation_id"]], "message": [message_id]})
            self.assertNotIn(" ", row["source"])
            self.assertNotIn("é", row["source"])

    def test_old_citation_is_updated_only_on_explicit_reimport_without_new_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            data = conversation()
            with Store(path) as old:
                old.import_conversation(data)
                row = dict(old.db.execute("SELECT * FROM eg_memories").fetchone())
                legacy_source = data["source"] + "#message=user-1"
                fingerprint = _digest([row["content"], legacy_source, row["kind"], row["scope"],
                                       row["status"], row["conversation_id"], row["message_id"]])
                with old.db:
                    old.db.execute("UPDATE eg_memories SET source=?,fingerprint=? WHERE id=?",
                                   (legacy_source, fingerprint, row["id"]))
                version = old.profile()["version"]
            with Store(path) as reopened:
                saved = dict(reopened.db.execute("SELECT * FROM eg_memories").fetchone())
                self.assertEqual(saved["source"], legacy_source)
                self.assertEqual(reopened.profile()["version"], version)
                runner = Runner(reopened)
                runner.start("Review evidence", offline=True)
                reopened.import_conversation(data)
                upgraded = dict(reopened.db.execute("SELECT * FROM eg_memories").fetchone())
                self.assertEqual(upgraded["id"], row["id"])
                self.assertEqual(upgraded["created_at"], row["created_at"])
                self.assertEqual(reopened.stats()["memories"], 1)
                self.assertEqual(parse_qs(urlsplit(upgraded["source"]).fragment),
                                 {"conversation": [data["id"]], "message": ["user-1"]})
                self.assertGreater(reopened.profile()["version"], version)
                self.assertEqual(runner.list(), [])
                version = reopened.profile()["version"]
                reopened.import_conversation(data)
                self.assertEqual(reopened.profile()["version"], version)
                self.assertEqual(reopened.stats()["memories"], 1)

    def test_unchanged_reimport_keeps_reviews_runs_and_version(self):
        data, ident = self.reviewed_conversation()
        runner = Runner(self.store)
        pending = runner.start("Review evidence", offline=True)
        profile = self.store.profile()
        memories = self.memory_rows()
        self.store.import_conversation(copy.deepcopy(data))
        self.assertEqual(self.store.profile(), profile)
        self.assertEqual(self.store.profile()["preferences"][0]["observation_id"], ident)
        self.assertEqual(self.memory_rows(), memories)
        self.assertEqual([row["id"] for row in runner.list()], [pending["run_id"]])


if __name__ == "__main__":
    unittest.main()
