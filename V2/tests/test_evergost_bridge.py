import json
import unittest
from evergost.memory import Store
from V2.runtime.evergost_bridge import prepare_turn,validate_user_forecast
from V2.runtime.persona import State

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.store=Store(":memory:")
        self.addCleanup(self.store.close)

    def test_default_does_not_read_profile(self):
        class Trap:
            def __getattr__(self,key):
                raise AssertionError("Store accessed without opt-in")
        turn,state=prepare_turn("Bonjour",State(),store=Trap())
        self.assertIsNone(turn["user_forecast_request"])
        self.assertTrue(turn["assistant_messages"])
        self.assertEqual(state.turn,1)

    def test_generic_forecast_separate(self):
        turn,_=prepare_turn("Bonjour",forecast=True)
        req=turn["user_forecast_request"]
        self.assertFalse(req["personalized"])
        self.assertNotEqual(req["messages"],turn["assistant_messages"])
        response={"request_id":req["request_id"],"abstain":False,"likely_reply":"Bonjour, et ensuite ?","evidence_ids":["situation"],"objections":[],"next_actions":[],"explorations":[],"uncertainties":[]}
        result=validate_user_forecast(req,response,model="synthetic")
        self.assertEqual(result["fidelity_status"],"not_measured")
        self.assertNotIn("Bonjour, et ensuite ?",json.dumps(turn["assistant_messages"],ensure_ascii=False))

    def test_personal_forecast_opt_in_and_read_only(self):
        self.store.add_memory("Le test de mémoire doit vérifier un identifiant synthétique.","fixture:memory",status="user_statement")
        before=self.store.db.total_changes
        turn,_=prepare_turn("Vérifie le test de mémoire.",forecast=True,personalized=True,store=self.store)
        req=turn["user_forecast_request"]
        self.assertTrue(req["personalized"])
        self.assertTrue(any(x["kind"]=="memory" for x in req["evidence"]))
        self.assertEqual(before,self.store.db.total_changes)
        self.assertNotIn("identifiant synthétique",json.dumps(turn["assistant_messages"],ensure_ascii=False))

    def test_stop_suppresses_forecast_and_assistant(self):
        turn,new=prepare_turn("Stop.",forecast=True,personalized=True,store=self.store,state=State(pending_riddle=True))
        self.assertEqual(turn["assistant_messages"],[])
        self.assertIsNone(turn["user_forecast_request"])
        self.assertFalse(new.pending_riddle)

    def test_opt_in_required(self):
        with self.assertRaises(ValueError): prepare_turn("Salut",personalized=True)
        with self.assertRaises(ValueError): prepare_turn("Salut",forecast=True,forecast_context=[{"id":"fixture"}])
