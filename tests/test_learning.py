"""Synthetic tests for user feedback and future context."""
import json
import unittest

from evergost.learning import record_feedback, relevant_feedback, research_memory
from evergost.memory import Store
from evergost.reactions import prepare_reaction
from evergost.workflow import Runner
from tests.test_workflow import ScriptedModel, FakeSources, answers


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def save(self, scope="project:alpha", **kwargs):
        data = {"situation": "Synthetic calibration", "method": "Method A",
                "outcome": "failed", "lesson": "Check the baseline first",
                "source": "fixture:explicit-feedback", "scope": scope}
        data.update(kwargs)
        return record_feedback(self.store, **data)

    def test_idempotent_not_a_preference(self):
        first = self.save()
        self.assertEqual(first["id"], self.save()["id"])
        self.assertEqual(self.store.stats()["memories"], 1)
        self.assertEqual(self.store.profile("project:alpha")["preferences"], [])

    def test_scope_and_nonlexical_recall(self):
        row = self.save()
        self.assertEqual(relevant_feedback(self.store, "unrelated", "project:alpha")[0]["id"], row["id"])
        self.assertEqual(relevant_feedback(self.store, "calibration", "project:beta"), [])
        self.assertEqual(relevant_feedback(self.store, "calibration", "global"), [])

    def test_global_feedback_requires_overlap(self):
        row = self.save(scope="global")
        self.assertEqual(relevant_feedback(self.store, "unrelated", "project:beta"), [])
        self.assertEqual(relevant_feedback(self.store, "calibration", "project:beta")[0]["id"], row["id"])

    def test_conflicting_outcomes_preserved(self):
        self.save()
        self.save(outcome="useful", source="fixture:second", lesson="A different context worked")
        rows = relevant_feedback(self.store, "calibration", "project:alpha")
        self.assertEqual({row["feedback"]["outcome"] for row in rows}, {"useful", "failed"})

    def test_no_duplicates_and_forget(self):
        row = self.save()
        self.assertEqual([x["id"] for x in research_memory(self.store, "calibration", "project:alpha")], [row["id"]])
        self.assertTrue(self.store.forget_memory(row["id"]))
        self.assertEqual(relevant_feedback(self.store, "calibration", "project:alpha"), [])

    def test_bad_feedback_is_not_written(self):
        for fields in ({"outcome": "verified"}, {"scope": "unknown"}, {"lesson": ""}, {"source": ""}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.save(**fields)
        self.assertEqual(self.store.stats()["memories"], 0)

    def test_research_and_reaction_context(self):
        record = self.save()
        model = ScriptedModel(answers())
        report = Runner(self.store, model, FakeSources()).start("New task", scope="project:alpha")
        self.assertEqual(report["state"], "completed")
        for messages in model.messages:
            context = json.loads(messages[1]["content"])
            self.assertIn(record["id"], [row["id"] for row in context["memories"]])
        personal = prepare_reaction(self.store, "New task", "project:alpha")
        self.assertIn("memory:" + str(record["id"]), [row["id"] for row in personal["evidence"]])
        generic = prepare_reaction(self.store, "New task", "project:alpha", personalized=False)
        self.assertEqual(len(generic["evidence"]), 1)

    def test_malformed_and_proposed_feedback_excluded(self):
        self.store.add_memory("not JSON", "fixture", "strategy_feedback", "project:alpha", "user_feedback")
        self.store.add_memory("candidate", "fixture", "strategy_feedback", "project:alpha", "proposed")
        self.assertEqual(relevant_feedback(self.store, "candidate", "project:alpha"), [])
