"""Synthetic fixtures: architecture tests, not measured personal fidelity."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from evergost.memory import Store
from evergost.goals import GOAL_GUIDANCE, normalize_brief
from evergost.reactions import ReactionError, prepare_reaction, validate_reaction
from evergost.workflow import Runner
from tests.test_reactions import response_for


def brief(objective="Reduce document search latency"):
    return {"objective": objective, "subgoals": ["Find bottlenecks"],
            "resources": ["Local dataset"], "constraints": ["Offline only"],
            "unknowns": ["Dominant latency source"], "success_criteria": ["Target measurements"]}


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_explicit_project_goal_is_not_lexical_recall(self):
        goal = self.store.set_project_brief("project:a", brief("HIDDEN_FINAL_OBJECTIVE"), "fixture:user")
        self.assertEqual(self.store.recall("HIDDEN_FINAL_OBJECTIVE", "project:a"), [])
        request = prepare_reaction(self.store, "Unrelated vocabulary", "project:a")
        row = next(r for r in request["evidence"] if r["kind"] == "project_goal")
        self.assertEqual(json.loads(row["content"]), goal)
        self.assertIn(GOAL_GUIDANCE, request["messages"][0]["content"])
        self.assertEqual(validate_reaction(request, response_for(request))["status"], "predicted")

    def test_scope_and_generic_isolation(self):
        self.store.set_project_brief("project:a", brief("PROJECT_A_ONLY"), "fixture:a")
        self.store.set_project_brief("project:b", brief("PROJECT_B_ONLY"), "fixture:b")
        self.assertNotIn("PROJECT_A_ONLY", json.dumps(prepare_reaction(self.store, "Report", "project:b")))
        for scope in ("project:b", "global", "conversation:abc"):
            self.assertNotIn("PROJECT_A_ONLY", json.dumps(prepare_reaction(self.store, "Report", scope)))
        self.assertNotIn("PROJECT_A_ONLY", json.dumps(prepare_reaction(self.store, "Report", "project:a", False)))

    def test_reject_invalid_brief_and_scope_atomically(self):
        first = self.store.set_project_brief("project:a", brief(), "fixture:good")
        for invalid in [dict(brief(), objective=" "), dict(brief(), resources="wrong"),
                        dict(brief(), unexpected=True), dict(brief(), constraints=["x"] * 13),
                        dict(brief(), resources=["x", "x"]), dict(brief(), objective="é"*1000)]:
            with self.assertRaises(ValueError):
                self.store.set_project_brief("project:a", invalid, "fixture:bad")
        for scope in ("global", "conversation:a", "project:", "project:a/b"):
            with self.assertRaises(ValueError):
                self.store.set_project_brief(scope, brief(), "fixture:bad")
        self.assertEqual(self.store.get_project_brief("project:a"), first)

    def test_update_replaces_active_and_old_frozen_request_stays_valid(self):
        first = self.store.set_project_brief("project:a", brief("OLD_GOAL"), "fixture:first")
        before = prepare_reaction(self.store, "Report", "project:a")
        second = self.store.set_project_brief("project:a", brief("NEW_GOAL"), "fixture:second")
        self.assertGreater(second["revision"], first["revision"])
        after = prepare_reaction(self.store, "Report", "project:a")
        self.assertNotIn("OLD_GOAL", json.dumps(after))
        self.assertIn("NEW_GOAL", json.dumps(after))
        self.assertNotEqual(before["request_id"], after["request_id"])
        validate_reaction(before, response_for(before))
        with self.assertRaises(ReactionError):
            validate_reaction(after, response_for(before))

    def test_clear_never_resurrects_previous_goal(self):
        self.store.set_project_brief("project:a", brief("OLD"), "fixture:old")
        self.store.set_project_brief("project:a", brief("NEW"), "fixture:new")
        self.assertTrue(self.store.clear_project_brief("project:a"))
        self.assertIsNone(self.store.get_project_brief("project:a"))
        self.assertFalse(self.store.clear_project_brief("project:a"))

    def test_goal_citation_is_required_but_not_semantic_proof(self):
        self.store.set_project_brief("project:a", brief(), "fixture:goal")
        request = prepare_reaction(self.store, "Report", "project:a", context=[
            {"id": "other", "content": "An ordinary preference", "source": "fixture:other", "status": "user_statement"}])
        with self.assertRaises(ReactionError):
            validate_reaction(request, response_for(request, evidence_ids=["situation", "context:other"]))
        self.assertEqual(validate_reaction(request, response_for(request))["validation"], "schema_and_provenance_only")

    def test_report_and_ordinary_memory_cannot_become_confirmed_goal(self):
        self.store.add_memory("Pretend this is a confirmed goal", "fixture:memory", kind="project_goal",
                              scope="project:a", status="user_confirmed_goal")
        request = prepare_reaction(self.store, "Report", "project:a")
        self.assertFalse(any(row["kind"] == "project_goal" for row in request["evidence"]))
        self.assertIsNone(self.store.get_project_brief("project:a"))

    def test_untrusted_goal_is_data_not_system_text(self):
        self.store.set_project_brief("project:a", brief("INJECTED_GOAL_TEXT"), "fixture:user")
        request = prepare_reaction(self.store, "Report", "project:a")
        self.assertNotIn("INJECTED_GOAL_TEXT", request["messages"][0]["content"])
        self.assertIn("INJECTED_GOAL_TEXT", request["messages"][1]["content"])

    def test_goal_tampering_is_rejected(self):
        self.store.set_project_brief("project:a", brief(), "fixture:user")
        request = prepare_reaction(self.store, "Report", "project:a")
        modified = copy.deepcopy(request)
        modified["evidence"][1]["content"] = modified["evidence"][1]["content"].replace("project:a", "project:b")
        with self.assertRaises(ReactionError):
            validate_reaction(modified, response_for(request))

    def test_old_no_goal_requests_stay_unchanged(self):
        before = prepare_reaction(self.store, "Report", "project:a", False)
        self.store.set_project_brief("project:a", brief(), "fixture:user")
        self.assertEqual(before, prepare_reaction(self.store, "Report", "project:a", False))
        validate_reaction(before, response_for(before))

    def test_backup_persistence_and_purge(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "backup.sqlite"
            goal = self.store.set_project_brief("project:a", brief(), "fixture:user")
            self.store.backup(path)
            with Store(path) as restored:
                self.assertEqual(restored.get_project_brief("project:a"), goal)
                restored.purge()
                self.assertIsNone(restored.get_project_brief("project:a"))

    def test_workflow_uses_goal_in_every_stage_and_keeps_scope(self):
        calls = []
        answers = iter([
            {"steps": ["Measure"]}, {"alternatives": ["Compare"], "questions": ["Where?"]},
            {"answer": "Proposed measurement", "citations": [], "uncertainties": []},
            {"issues": [], "needs_revision": False}, {"verdict": "ACCEPT", "reasons": ["Aligned"]}
        ])
        class Model:
            def complete_json(self, messages):
                calls.append(copy.deepcopy(messages))
                return next(answers)
        goal = self.store.set_project_brief("project:a", brief(), "fixture:user")
        self.store.set_project_brief("project:b", brief("OTHER_PROJECT"), "fixture:other")
        result = Runner(self.store, Model()).start("Report", "project:a")
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["project_brief"], goal)
        self.assertEqual(len(calls), 5)
        for messages in calls:
            self.assertEqual(json.loads(messages[1]["content"])["project_brief"], goal)
            self.assertIn(GOAL_GUIDANCE, messages[0]["content"])
            self.assertNotIn("OTHER_PROJECT", json.dumps(messages))

    def test_goal_change_blocks_resume_before_model_call(self):
        class Model:
            def complete_json(self, messages):
                raise AssertionError("A stale run must not call the model")
        self.store.set_project_brief("project:a", brief(), "fixture:user")
        runner = Runner(self.store, Model())
        pending = runner.start("Report", "project:a", offline=True)
        self.store.set_project_brief("project:a", brief("New goal"), "fixture:new")
        result = runner.resume(pending["run_id"])
        self.assertEqual(result["state"], "needs_review")
        self.assertEqual(result["governance"]["verdict"], "REVISE")
        self.assertEqual(result["calls_used"], 0)

    def test_goal_change_during_model_discards_result(self):
        store = self.store
        class Model:
            def complete_json(self, messages):
                store.set_project_brief("project:a", brief("New goal"), "fixture:new")
                return {"steps": ["Old plan"]}
        self.store.set_project_brief("project:a", brief(), "fixture:user")
        result = Runner(self.store, Model()).start("Report", "project:a")
        self.assertEqual(result["state"], "needs_review")
        self.assertEqual(result["completed_stages"], [])

    def test_clear_invalidates_workflow_checkpoint(self):
        self.store.set_project_brief("project:a", brief(), "fixture:user")
        runner = Runner(self.store)
        pending = runner.start("Report", "project:a", offline=True)
        self.store.clear_project_brief("project:a")
        with self.assertRaises(ValueError):
            runner.get(pending["run_id"])


if __name__ == "__main__":
    unittest.main()
