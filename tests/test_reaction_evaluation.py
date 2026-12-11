"""Synthetic protocol tests; these do not measure an individual user's fidelity."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evergost.memory import Store
from evergost.reaction_evaluation import (
    attach_actual, evaluate_records, freeze_prediction, load_record,
)


FREEZE = "2026-01-02T12:00:00Z"
REVEAL = "2026-01-03T12:00:00Z"
OBSERVED = "2026-01-03T11:00:00Z"


def prediction(personalized=True, situation="A synthetic task has been completed.", reply="Continue.", abstain=False):
    from evergost.reactions import prepare_reaction, validate_reaction
    with Store(":memory:") as store:
        request = prepare_reaction(store, situation, personalized=personalized, context=[{
            "id": "synthetic-history", "content": "The synthetic user asks to continue completed tasks.",
            "source": "synthetic:user-history", "status": "user_statement",
        }])
    raw = {
        "request_id": request["request_id"], "abstain": abstain,
        "likely_reply": "" if abstain else reply,
        "evidence_ids": ["situation", "context:synthetic-history"] if personalized else ["situation"],
        "objections": [], "next_actions": [], "explorations": [],
        "uncertainties": ["The user's actual reaction is unknown."],
    }
    return request, validate_reaction(request, raw, model="synthetic-test-model")


class ReactionEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def freeze(self, name="p.json", case_id="case-1", personalized=True, **kwargs):
        request, response = prediction(personalized=personalized, **kwargs)
        with patch("evergost.reaction_evaluation._now", return_value=FREEZE):
            record = freeze_prediction(self.root / name, request, response, case_id)
        return record

    def observe(self, prediction_name="p.json", name="o.json", reply="Continue.", **kwargs):
        with patch("evergost.reaction_evaluation._now", return_value=REVEAL):
            return attach_actual(self.root / prediction_name, self.root / name,
                                 reply, "synthetic:user-reply", observed_at=OBSERVED, **kwargs)

    def test_unknown_answer_remains_pending_and_has_no_accuracy(self):
        frozen = self.freeze()
        scores = evaluate_records([frozen])
        self.assertEqual(scores["overall"]["pending"], 1)
        self.assertEqual(scores["overall"]["observed"], 0)
        self.assertIsNone(scores["overall"]["exact_text_agreement"])
        self.assertIsNone(scores["overall"]["semantic_agreement"])
        self.assertEqual(scores["fidelity_status"], "not_established")
        self.assertEqual(load_record(self.root / "p.json"), frozen)

    def test_observation_preserves_original_prediction(self):
        frozen = self.freeze()
        original = (self.root / "p.json").read_bytes()
        observed = self.observe()
        self.assertEqual((self.root / "p.json").read_bytes(), original)
        self.assertEqual(observed["prediction_record"], frozen)
        self.assertEqual(evaluate_records([observed])["overall"]["exact_text_agreement"], 1.0)
        self.assertIsNone(evaluate_records([observed])["overall"]["semantic_agreement"])
        self.assertEqual(load_record(self.root / "o.json"), observed)

    def test_freeze_is_exclusive_and_private(self):
        self.freeze()
        with self.assertRaises(FileExistsError):
            self.freeze()
        if os.name != "nt":
            self.assertEqual((self.root / "p.json").stat().st_mode & 0o777, 0o600)
        self.observe()
        with self.assertRaises(FileExistsError):
            self.observe()

    def test_declared_label_leakage_and_structured_label_fields_rejected(self):
        request, response = prediction()
        with self.assertRaisesRegex(ValueError, "disclosed"):
            freeze_prediction(self.root / "bad.json", request, response, "c", label_disclosed_before_prediction=True)
        request["expected_reply"] = "Continue."
        with self.assertRaisesRegex(ValueError, "label"):
            freeze_prediction(self.root / "bad.json", request, response, "c")
        self.assertFalse((self.root / "bad.json").exists())

    def test_changed_request_or_prediction_cannot_be_frozen(self):
        request, response = prediction()
        request["situation_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            freeze_prediction(self.root / "bad.json", request, response, "c")
        request, response = prediction()
        response["situation_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            freeze_prediction(self.root / "bad.json", request, response, "c")

    def test_future_prediction_and_pre_freeze_observation_rejected(self):
        request, response = prediction()
        with patch("evergost.reaction_evaluation._now", return_value=FREEZE):
            with self.assertRaises(ValueError):
                freeze_prediction(self.root / "bad.json", request, response, "c", predicted_at=REVEAL)
        self.freeze()
        with patch("evergost.reaction_evaluation._now", return_value=REVEAL):
            for observed in ("2026-01-01T10:00:00Z", "2026-01-04T10:00:00Z"):
                with self.subTest(observed=observed), self.assertRaises(ValueError):
                    attach_actual(self.root / "p.json", self.root / "bad.json", "Continue.", "synthetic:reply", observed)
        self.assertFalse((self.root / "bad.json").exists())

    def test_non_utc_naive_or_invalid_timestamps_rejected(self):
        request, response = prediction()
        for timestamp in ("2026-01-01", "2026-01-01T10:00:00", "2026-01-01T10:00:00+02:00", "garbage"):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                freeze_prediction(self.root / "bad.json", request, response, "c", predicted_at=timestamp)

    def test_changed_record_and_duplicate_json_keys_rejected(self):
        record = self.freeze()
        record["prediction"]["likely_reply"] = "An edited prediction"
        with self.assertRaisesRegex(ValueError, "integrity"):
            evaluate_records([record])
        bad = self.root / "duplicate.json"
        bad.write_text('{"schema_version":1,"schema_version":2}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            load_record(bad)

    def test_missing_provenance_and_non_human_assessments_rejected(self):
        self.freeze()
        with patch("evergost.reaction_evaluation._now", return_value=REVEAL):
            with self.assertRaises(ValueError):
                attach_actual(self.root / "p.json", self.root / "bad.json", "Continue.", "")
        assessment = {"rater_type": "model", "rater_id": "judge", "agreement": True,
                      "source": "synthetic:rating", "assessed_at": REVEAL}
        with self.assertRaisesRegex(ValueError, "human"):
            self.observe(assessment=assessment)

    def test_explicit_human_assessment_is_separate_from_literal_agreement(self):
        self.freeze()
        assessment = {"rater_type": "human", "rater_id": "synthetic-person", "agreement": True,
                      "source": "synthetic:human-label", "assessed_at": REVEAL}
        record = self.observe(reply="Keep going.", assessment=assessment)
        scores = evaluate_records([record])["overall"]
        self.assertEqual(scores["exact_text_agreement"], 0.0)
        self.assertEqual(scores["semantic_agreement"], 1.0)
        self.assertEqual(scores["declared_human_assessments"], 1)
        assessment["agreement"] = False
        self.assertTrue(record["assessment"]["agreement"])

    def test_abstention_counts_coverage_but_never_a_correct_answer(self):
        self.freeze(abstain=True)
        record = self.observe()
        scores = evaluate_records([record])["overall"]
        self.assertEqual(scores["abstentions"], 1)
        self.assertEqual(scores["coverage"], 0.0)
        self.assertEqual(scores["exact_text_agreement"], 0.0)

    def test_abstention_cannot_receive_positive_semantic_agreement(self):
        self.freeze(abstain=True)
        assessment = {"rater_type": "human", "rater_id": "synthetic-person", "agreement": True,
                      "source": "synthetic:human-label", "assessed_at": REVEAL}
        with self.assertRaisesRegex(ValueError, "abstention"):
            self.observe(assessment=assessment)

    def test_pairing_uses_same_situation_and_waits_for_both_labels(self):
        generic = self.freeze("g.json", personalized=False, reply="Ask for detail.")
        personal = self.freeze("p.json", personalized=True)
        result = evaluate_records([generic, personal])
        self.assertEqual(result["paired"]["pairs"], 1)
        self.assertEqual(result["paired"]["pending_pairs"], 1)
        self.assertIsNone(result["paired"]["exact_text_agreement_delta"])
        personal = self.observe()
        self.assertIsNone(evaluate_records([generic, personal])["paired"]["exact_text_agreement_delta"])
        generic = self.observe("g.json", "go.json")
        result = evaluate_records([generic, personal])
        self.assertEqual(result["paired"]["complete_pairs"], 1)
        self.assertEqual(result["paired"]["exact_text_agreement_delta"], 1.0)

    def test_mismatched_cases_or_actual_answers_are_not_paired(self):
        generic = self.freeze("g.json", personalized=False, situation="A different raw report")
        personal = self.freeze("p.json", personalized=True)
        with self.assertRaisesRegex(ValueError, "different raw situations"):
            evaluate_records([generic, personal])
        generic = self.freeze("g2.json", case_id="case-2", personalized=False)
        personal = self.freeze("p2.json", case_id="case-2", personalized=True)
        generic = self.observe("g2.json", "go.json", reply="Different actual reply")
        personal = self.observe("p2.json", "po.json")
        with self.assertRaisesRegex(ValueError, "different actual replies"):
            evaluate_records([generic, personal])

    def test_duplicates_cannot_inflate_sample_count(self):
        record = self.freeze()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            evaluate_records([record, record])
        observed = self.observe()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            evaluate_records([record, observed])

    def test_historical_answer_not_mislabelled_prospective(self):
        self.freeze()
        record = self.observe(actual_created_at="2026-01-01T10:00:00Z")
        self.assertEqual(evaluate_records([record])["response_timing"]["retrospective_blind"], 1)
        with self.assertRaises(ValueError):
            self.observe(name="bad.json", actual_created_at="2026-01-04T10:00:00Z")

    def test_literal_normalization_does_not_ignore_punctuation_or_case(self):
        self.freeze(reply="  Continue.\n")
        observed = self.observe(reply="Continue.")
        self.assertEqual(evaluate_records([observed])["overall"]["exact_text_agreement"], 1.0)
        observed = self.observe(name="o2.json", reply="continue")
        self.assertEqual(evaluate_records([observed])["overall"]["exact_text_agreement"], 0.0)

    def test_empty_dataset_returns_no_claim_of_agreement(self):
        scores = evaluate_records([])
        self.assertEqual(scores["cases"], 0)
        self.assertIsNone(scores["overall"]["exact_text_agreement"])
        self.assertIsNone(scores["overall"]["coverage"])
        self.assertEqual(scores["fidelity_status"], "not_established")


if __name__ == "__main__":
    unittest.main()
