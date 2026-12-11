import unittest

from evergost.memory import Store
from evergost.progress import review_run, progress_report, run_metrics
from evergost.workflow import Runner
from tests.test_workflow import ScriptedModel, FakeSources, answers


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def run_case(self, scope="project:demo", name="fixture"):
        model = ScriptedModel(answers())
        model.model = name
        return Runner(self.store, model, FakeSources()).start("Synthetic task", scope=scope)

    def score(self, ident, n=3, cohort="demo-v1", source="fixture:rating"):
        return review_run(self.store, ident, dict(goal=n, evidence=n, novelty=n, usefulness=n), cohort, source)

    def test_automatic_metrics_separate_from_user_quality(self):
        result = self.run_case()
        self.assertEqual(result["process_metrics"]["model_calls"], 5)
        self.assertEqual(result["process_metrics"]["models"], ["fixture"])
        self.assertEqual(result["process_metrics"]["quality_status"], "not_measured_by_process_metrics")
        report = progress_report(self.store, "project:demo")
        self.assertEqual(report["process"]["accepted"], 1)
        self.assertEqual(report["human_quality"]["rated_runs"], 0)
        self.assertIsNone(report["human_quality"]["mean_scores"])
        self.assertEqual(report["learning_improvement_status"], "not_independently_established")

    def test_rating_dedup_and_latest_rating(self):
        ident = self.run_case()["run_id"]
        self.assertEqual(self.score(ident)["review_id"], self.score(ident)["review_id"])
        self.score(ident, 4)
        report = progress_report(self.store, "project:demo")
        self.assertEqual(report["human_quality"]["rated_runs"], 1)
        self.assertEqual(report["human_quality"]["mean_scores"]["novelty"], 4)
        self.score(ident, 3)
        self.assertEqual(progress_report(self.store, "project:demo")["human_quality"]["mean_scores"]["novelty"], 3)
        self.assertEqual(progress_report(self.store, "project:other")["human_quality"]["rated_runs"], 0)

    def test_descriptive_comparison_only_with_two_complete_windows(self):
        for i in range(6):
            ident = self.run_case()["run_id"]
            self.score(ident, 1 if i < 3 else 3)
        report = progress_report(self.store, "project:demo", window=3)
        self.assertEqual(report["human_quality"]["comparison_status"], "descriptive_same_cohort_and_model")
        self.assertEqual(report["human_quality"]["recent_minus_previous"]["goal"], 2)
        self.assertEqual(report["learning_improvement_status"], "not_independently_established")
        self.score(self.run_case(name="other")["run_id"], 4)
        report = progress_report(self.store, "project:demo", window=3)
        self.assertEqual(report["human_quality"]["comparison_status"], "mixed_cohort_or_model")
        self.assertIsNone(report["human_quality"]["recent_minus_previous"])

    def test_invalid_ratings_and_unfinished_runs(self):
        pending = Runner(self.store).start("Not executed", offline=True)
        with self.assertRaises(ValueError):
            self.score(pending["run_id"])
        ident = self.run_case()["run_id"]
        for n in (True, 5, -1):
            with self.assertRaises(ValueError):
                self.score(ident, n)
        self.assertEqual(progress_report(self.store, "project:demo")["human_quality"]["rated_runs"], 0)

    def test_forget_cascades_and_purge(self):
        memory = self.store.add_memory("Synthetic memory", "fixture")
        self.score(self.run_case()["run_id"])
        self.assertTrue(self.store.forget_memory(memory))
        self.assertEqual(progress_report(self.store, "project:demo")["human_quality"]["rated_runs"], 0)
        self.score(self.run_case()["run_id"])
        self.store.purge()
        self.assertEqual(progress_report(self.store, "project:demo")["runs_in_window"], 0)
