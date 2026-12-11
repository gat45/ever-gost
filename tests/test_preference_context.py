"""Reviewed wording must survive the profile-to-research boundary."""
import json
import unittest
from unittest.mock import Mock

from evergost.interview import propose_answer
from evergost.memory import Store
from evergost.workflow import Runner


class PreferenceContextTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def answer(self, text, source, scope="global", accepted=True):
        ident = propose_answer(self.store, "next_move", text, source, scope)["observation_id"]
        if accepted is not None:
            self.store.review_observation(ident, accepted)
        return ident

    def test_reviewed_interview_wording_reaches_every_research_stage(self):
        reply = "Test the largest unresolved assumption before adding another feature."
        ident = self.answer(reply, "synthetic:interview", "project:demo")
        observation = self.store.observations("accepted")[0]
        model = Mock()
        model.complete_json.side_effect = [
            {"steps": ["Review the synthetic result"]},
            {"alternatives": [], "questions": []},
            {"answer": "Synthetic response.", "citations": [], "uncertainties": []},
            {"issues": [], "needs_revision": False},
            {"verdict": "ACCEPT", "reasons": ["Synthetic test"]},
        ]
        result = Runner(self.store, model).start("Review the report", scope="project:demo")
        self.assertEqual(result["state"], "completed")
        self.assertEqual(model.complete_json.call_count, 5)
        for call in model.complete_json.call_args_list:
            messages = call.args[0]
            preference = json.loads(messages[1]["content"])["confirmed_preferences"][0]
            self.assertEqual(preference["observation_id"], ident)
            self.assertEqual(preference["correction"], reply)
            self.assertEqual(preference["context"], observation["context"])
            self.assertEqual(preference["source"], "synthetic:interview")
            self.assertNotIn(reply, messages[0]["content"])

    def test_local_override_and_revocation_select_the_correct_reviewed_wording(self):
        self.answer("Global synthetic answer", "synthetic:global")
        local = self.answer("Local synthetic answer", "synthetic:local", "project:a")
        self.assertEqual(self.store.profile("project:a")["preferences"][0]["correction"],
                         "Local synthetic answer")
        self.assertEqual(self.store.profile("project:b")["preferences"][0]["correction"],
                         "Global synthetic answer")
        self.store.review_observation(local, False)
        self.assertEqual(self.store.profile("project:a")["preferences"][0]["correction"],
                         "Global synthetic answer")

    def test_unreviewed_rejected_and_other_project_answers_stay_out_of_research(self):
        self.answer("Pending synthetic answer", "synthetic:pending", accepted=None)
        self.answer("Rejected synthetic answer", "synthetic:rejected", accepted=False)
        self.answer("Other project synthetic answer", "synthetic:other", "project:other")
        model = Mock()
        model.complete_json.return_value = {"steps": ["Review synthetic material"]}
        result = Runner(self.store, model).start("Review the report", scope="project:demo", max_calls=1)
        self.assertEqual(result["state"], "budget_exhausted")
        messages = model.complete_json.call_args.args[0]
        context = json.loads(messages[1]["content"])
        self.assertEqual(context["confirmed_preferences"], [])
        for marker in ("Pending synthetic answer", "Rejected synthetic answer", "Other project synthetic answer"):
            self.assertNotIn(marker, json.dumps(messages))


if __name__ == "__main__":
    unittest.main()
