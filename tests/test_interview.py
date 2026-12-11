"""Synthetic tests for optional, scoped interviews."""
import unittest
from evergost.interview import AXES, audit_profile, propose_answer
from evergost.memory import Store
from evergost.mcp import MCPServer
from evergost.reactions import prepare_reaction


class InterviewTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_empty_profile_questions_read_only(self):
        before = self.store.db.total_changes
        result = audit_profile(self.store)
        self.assertEqual(self.store.db.total_changes, before)
        self.assertEqual(result["total_dimensions"], len(AXES))
        self.assertEqual(result["confirmed_count"], 0)
        self.assertEqual([q["id"] for q in result["questions"]], ["next_move", "curiosity", "tradeoff"])
        self.assertEqual(result["fidelity_status"], "not_measured")

    def test_proposed_answer_not_activated_before_review(self):
        p = propose_answer(self.store, "next_move", "Choose the most informative experiment", "fixture:user")
        self.assertEqual(self.store.profile()["preferences"], [])
        result = audit_profile(self.store)
        self.assertEqual(result["pending_count"], 1)
        self.assertNotIn("next_move", [q["id"] for q in result["questions"]])
        self.assertNotIn("most informative", str(prepare_reaction(self.store, "Report")))
        self.store.review_observation(p["observation_id"], True)
        result = audit_profile(self.store)
        self.assertEqual(result["confirmed_count"], 1)
        self.assertEqual(result["pending_count"], 0)
        self.assertIn("most informative", str(prepare_reaction(self.store, "Report")))

    def test_scope_and_review_rejection(self):
        p = propose_answer(self.store, "tradeoff", "Answer A", "fixture:a", "project:a")
        self.assertEqual(audit_profile(self.store, "project:b")["pending_count"], 0)
        self.store.review_observation(p["observation_id"], True)
        self.assertEqual(audit_profile(self.store, "project:a")["confirmed_count"], 1)
        self.assertEqual(audit_profile(self.store, "project:b")["confirmed_count"], 0)
        self.store.review_observation(p["observation_id"], False)
        self.assertEqual(audit_profile(self.store, "project:a")["confirmed_count"], 0)

    def test_related_signal_is_not_full_answer(self):
        ident = self.store.add_observations([{"rule": "deepen_research",
            "context": "fixture", "correction": "Cross-check", "source": "fixture:review"}])[0]
        self.store.review_observation(ident, True)
        row = audit_profile(self.store)["dimensions"][0]
        self.assertEqual(row["status"], "unresolved")
        self.assertEqual(row["related_confirmed_preferences"][0]["rule"], "deepen_research")

    def test_invalid_inputs_do_not_write(self):
        before = self.store.db.total_changes
        for limit in (0, 6, True, None):
            with self.assertRaises(ValueError):
                audit_profile(self.store, limit=limit)
        for dimension, reply, source in [("unknown", "x", "s"), ("next_move", "", "s"),
                                         ("next_move", "x", ""), ("next_move", "é"*4001, "s")]:
            with self.assertRaises(ValueError):
                propose_answer(self.store, dimension, reply, source)
        self.assertEqual(self.store.db.total_changes, before)

    def test_mcp_audit_is_read_only(self):
        before = self.store.db.total_changes
        result = MCPServer(self.store).call_tool("evergost_profile_audit", {"limit": 1})
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["questions"][0]["id"], "next_move")
        self.assertEqual(self.store.db.total_changes, before)

    def test_no_question_after_all_dimensions_reviewed(self):
        for dimension, *_ in AXES:
            p = propose_answer(self.store, dimension, "Synthetic answer", "fixture:user")
            self.store.review_observation(p["observation_id"], True)
        result = audit_profile(self.store)
        self.assertEqual(result["questions"], [])
        self.assertEqual(result["confirmed_count"], len(AXES))


if __name__ == "__main__":
    unittest.main()
