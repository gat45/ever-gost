import copy
import unittest

from evergost.analysis import AnalysisError, analyze, detect_control


def conversation(text, **overrides):
    result = {"id": "synthetic", "source": "fixture", "messages": [
        {"id": "a", "role": "assistant", "content": "Voici une proposition."},
        {"id": "u", "role": "user", "content": text}]}
    result.update(overrides)
    return result


class FakeModel:
    def __init__(self, value):
        self.value = value
        self.messages = None

    def complete_json(self, messages):
        self.messages = messages
        return self.value


def semantic_candidate(**overrides):
    record = {"rule": "deepen_research", "message_id": "u", "evidence": "Croise les sources",
              "polarity": "support", "reason": "A second source is requested.", "scope": "global"}
    record.update(overrides)
    return record


class AnalysisTests(unittest.TestCase):
    def test_evidence_and_research_cues_have_provenance(self):
        records = analyze(conversation("Vérifie et creuse"))
        self.assertEqual({r["rule"] for r in records}, {"verify_evidence", "deepen_research"})
        self.assertTrue(all(r["status"] == "proposed" for r in records))
        self.assertTrue(all(r["kind"] == "heuristic" for r in records))
        self.assertTrue(all(r["message_id"] == "u" and r["source"] == "fixture" for r in records))
        self.assertEqual(records[0]["context"], "assistant: Voici une proposition.")

    def test_assistant_code_and_quoted_material_not_preferences(self):
        for text in ['Il a dit "code et vérifie".', "« Creuse et vérifie »",
                     "```python\n# code test\n```", "> Creuse\n> Vérifie", "`code`"]:
            with self.subTest(text=text):
                self.assertEqual(analyze(conversation(text)), [])
        data = conversation("ok")
        data["messages"][0]["content"] = "Code, creuse, corrige et vérifie"
        self.assertEqual(analyze(data), [])

    def test_stop_is_control_not_verbosity(self):
        for text in ["Stop", "Stop, stop, stop. Tu parles trop long", "Arrête", "Pause"]:
            with self.subTest(text=text):
                self.assertEqual(detect_control(text), "stop")
                self.assertEqual(analyze(conversation(text)), [])
        self.assertIsNone(detect_control("Ne t'arrête pas"))
        self.assertIsNone(detect_control("don't stop"))
        self.assertIsNone(detect_control('Le mot "stop"'))
        self.assertEqual(detect_control("Reprends la recherche"), "resume")
        self.assertEqual(detect_control("Ne continue pas"), "stop")
        self.assertEqual(detect_control("Continue pas"), "stop")

    def test_negated_execution_and_verification(self):
        records = analyze(conversation("Cette fois, ne code pas. Ne fais pas de test."))
        self.assertEqual({(r["rule"], r["polarity"]) for r in records},
                         {("execute_requested", "oppose"), ("verify_evidence", "oppose")})
        self.assertTrue(all(r["scope"] == "conversation:synthetic" for r in records))

    def test_negation_stays_in_its_clause(self):
        records = analyze(conversation("Ne code pas, mais vérifie les sources."))
        values = {r["rule"]: r["polarity"] for r in records}
        self.assertEqual(values["execute_requested"], "oppose")
        self.assertEqual(values["verify_evidence"], "support")

    def test_question_and_noun_are_not_execution(self):
        for text in ["Pourquoi tu codes ?", "C'est quoi ce code ?", "Le code fonctionne.",
                     "Les tests sont verts.", "Ce n'est pas trop long."]:
            with self.subTest(text=text):
                self.assertEqual(analyze(conversation(text)), [])
        self.assertIn("execute_requested", {r["rule"] for r in analyze(conversation("Peux-tu coder cela ?"))})

    def test_past_descriptions_and_ambiguous_negation_require_semantics(self):
        for text in ["J'ai vérifié les sources hier.", "Il y a un test dans le dossier.",
                     "Sans test on ne sait rien."]:
            with self.subTest(text=text):
                self.assertEqual(analyze(conversation(text)), [])

    def test_developer_messages_are_valid_but_not_training_examples(self):
        data = conversation("ok")
        data["messages"].insert(0, {"id": "d", "role": "developer", "content": "Code, creuse et vérifie."})
        self.assertEqual(analyze(data), [])

    def test_repeated_correction_keeps_each_source(self):
        data = conversation("Creuse")
        data["messages"].append({"id": "u2", "role": "user", "content": "Creuse encore"})
        records = analyze(data)
        self.assertEqual([r["message_id"] for r in records], ["u", "u2"])

    def test_context_is_bounded_and_conversation_local(self):
        first = analyze(conversation("Creuse"))
        second = analyze({"id": "other", "messages": [{"role": "user", "content": "Creuse"}]})
        self.assertTrue(first[0]["context"])
        self.assertEqual(second[0]["context"], "")
        self.assertEqual(second[0]["source"], "conversation:other")

    def test_targets_and_recovery(self):
        values = {r["rule"] for r in analyze(conversation("Tu as oublié. La cible est le téléphone. Corrige."))}
        self.assertEqual(values, {"recover_context", "stay_on_target", "correct_error"})

    def test_invalid_input_is_not_silently_discarded(self):
        bad = [None, [], {}, {"id": "a", "messages": "text"},
               {"id": "a", "messages": [None]},
               {"id": "a", "messages": [{"role": "user", "content": []}]},
               {"id": "a", "messages": [{"role": "unknown", "content": "x"}]},
               {"id": "a", "source": None, "messages": []}]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(AnalysisError):
                analyze(item)
        data = conversation("Creuse")
        data["messages"][1]["id"] = "a"
        with self.assertRaises(AnalysisError):
            analyze(data)

    def test_semantic_output_is_still_an_unconfirmed_proposal(self):
        model = FakeModel({"observations": [semantic_candidate()]})
        data = conversation("Croise les sources")
        original = copy.deepcopy(data)
        records = analyze(data, model)
        self.assertEqual(data, original)
        self.assertEqual(records[0]["status"], "proposed")
        self.assertEqual(records[0]["kind"], "semantic")
        self.assertEqual(records[0]["evidence"], "Croise les sources")
        self.assertEqual(model.messages[0]["role"], "system")

    def test_semantic_fabricated_or_wrong_role_provenance_is_rejected(self):
        for candidate in [semantic_candidate(message_id="nonexistent"),
                          semantic_candidate(message_id="a", evidence="Voici une proposition."),
                          semantic_candidate(evidence="Invented quote"),
                          semantic_candidate(rule="depression"),
                          semantic_candidate(polarity="certain"),
                          semantic_candidate(scope="everything")]:
            with self.subTest(candidate=candidate), self.assertRaises(AnalysisError):
                analyze(conversation("Croise les sources"), FakeModel({"observations": [candidate]}))

    def test_semantic_quoted_material_and_stop_cannot_be_promoted(self):
        for text, evidence in [('Il a dit "Croise les sources"', "Croise les sources"), ("Stop", "Stop")]:
            with self.subTest(text=text), self.assertRaises(AnalysisError):
                analyze(conversation(text), FakeModel({"observations": [semantic_candidate(evidence=evidence)]}))

    def test_semantic_extra_fields_and_duplicates_rejected(self):
        candidate = semantic_candidate()
        extra = dict(candidate, status="confirmed")
        for value in [{"observations": [extra]}, {"observations": [candidate, candidate]},
                      {"observations": [], "personality": "Invented"}, {"observations": None}]:
            with self.subTest(value=value), self.assertRaises(AnalysisError):
                analyze(conversation("Croise les sources"), FakeModel(value))


if __name__ == "__main__":
    unittest.main()
