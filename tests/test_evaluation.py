"""Synthetic cases only: evaluation protocol and leakage regression tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from evergost.evaluation import (
    chronological_split, compare_predictions, evaluate_rules,
    export_dpo_preferences, load_cases, score_predictions, validate_cases,
)


def case(identifier, day, rules=None, group=None):
    return {"id": identifier, "group_id": group or identifier,
            "created_at": f"2026-01-{day:02d}T12:00:00Z",
            "task": "Inspect a synthetic experiment.",
            "expected_rules": rules if rules is not None else ["verify"]}


class EvaluationTests(unittest.TestCase):
    def test_load_json_and_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            for suffix in (".json", ".jsonl"):
                path = Path(directory) / ("cases" + suffix)
                rows = [case("a", 1), case("b", 2)]
                path.write_text(json.dumps(rows) if suffix == ".json" else
                                "\n".join(json.dumps(row) for row in rows), encoding="utf-8")
                self.assertEqual(load_cases(path), rows)

    def test_timestamp_and_duplicate_validation(self):
        for timestamp in ("2026-01-01", "2026-01-01T10:00:00+02:00", "no-date"):
            row = {**case("a", 1), "created_at": timestamp}
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                validate_cases([row])
        with self.assertRaises(ValueError):
            validate_cases([case("a", 1), case("a", 2)])
        with self.assertRaises(ValueError):
            validate_cases([case("a", 1, ["verify", "verify"])])

    def test_grouped_split_preserves_time_and_conversation(self):
        rows = [case("c", 4, group="new"), case("a", 1, group="old"),
                case("d", 5, group="new"), case("b", 2, group="old")]
        train, test = chronological_split(rows)
        self.assertEqual([row["id"] for row in train], ["a", "b"])
        self.assertEqual([row["id"] for row in test], ["c", "d"])
        self.assertTrue(set(row["group_id"] for row in train).isdisjoint(
            row["group_id"] for row in test))
        self.assertLess(max(row["created_at"] for row in train),
                        min(row["created_at"] for row in test))

    def test_overlapping_groups_rejected(self):
        rows = [case("a", 1, group="one"), case("b", 4, group="one"),
                case("c", 3, group="two")]
        with self.assertRaisesRegex(ValueError, "overlap"):
            chronological_split(rows)
        with self.assertRaises(ValueError):
            chronological_split([case("a", 1)])
        for fraction in (0, 1, float("nan"), True):
            with self.subTest(fraction=fraction), self.assertRaises(ValueError):
                chronological_split([case("a", 1), case("b", 2)], fraction)

    def test_score_exact_and_micro_not_accuracy_of_labels(self):
        rows = [case("a", 1, ["verify", "remember"]), case("b", 2, ["verify"])]
        score = score_predictions(rows, [{"id": "a", "rules": ["verify", "invent"]},
                                        {"id": "b", "rules": ["verify"]}])
        self.assertEqual(score["exact_match"], .5)
        self.assertAlmostEqual(score["micro_precision"], 2 / 3)
        self.assertAlmostEqual(score["micro_recall"], 2 / 3)
        self.assertIsNone(score["brier_score"])
        self.assertEqual(score["n_samples"], 2)

    def test_missing_predictions_never_count_as_correct_empty_set(self):
        score = score_predictions([case("a", 1, [])], [])
        self.assertEqual(score["missing_prediction_ids"], ["a"])
        self.assertEqual(score["accuracy"], 0)
        self.assertEqual(score["missing_predictions"], 1)
        self.assertEqual(score["micro_f1"], 0)

    def test_unknown_duplicate_invalid_predictions_rejected(self):
        rows = [case("a", 1)]
        for predictions in ([{"id": "other", "rules": []}],
                            [{"id": "a", "rules": []}] * 2,
                            [{"id": "a", "rules": "verify"}]):
            with self.subTest(predictions=predictions), self.assertRaises(ValueError):
                score_predictions(rows, predictions)
        for probability in (-.1, 1.1, float("nan"), float("inf"), True, "0.7"):
            with self.subTest(probability=probability), self.assertRaises(ValueError):
                score_predictions(rows, [{"id": "a", "rules": ["verify"],
                                          "probabilities": {"verify": probability}}])

    def test_brier_requires_complete_comparable_matrix(self):
        rows = [case("a", 1, ["verify"]), case("b", 2, [])]
        predictions = [{"id": "a", "rules": ["verify"], "probabilities": {"verify": .8}},
                       {"id": "b", "rules": [], "probabilities": {"verify": .3}}]
        score = score_predictions(rows, predictions)
        self.assertAlmostEqual(score["brier_score"], (.04 + .09) / 2)
        self.assertEqual(score["brier_n_values"], 2)
        self.assertEqual(score["calibration_status"], "complete")
        predictions[1]["probabilities"] = {}
        self.assertIsNone(score_predictions(rows, predictions)["brier_score"])

    def test_comparison_and_empty_data(self):
        rows = [case("a", 1)]
        result = compare_predictions(rows, [{"id": "a", "rules": []}],
                                     [{"id": "a", "rules": ["verify"]}])
        self.assertEqual(result["delta"]["accuracy"], 1)
        with self.assertRaises(ValueError):
            score_predictions([], [])

    def test_predictor_cannot_receive_labels_or_objection(self):
        seen = []
        def predictor(visible):
            seen.append(visible)
            self.assertNotIn("expected_rules", visible)
            self.assertNotIn("objection", visible)
            return ["verify"]
        row = {**case("a", 1), "objection": "Synthetic label annotation"}
        result = evaluate_rules([row], predictor)
        self.assertEqual(result["metrics"]["accuracy"], 1)
        self.assertEqual(len(seen), 1)
        with self.assertRaises(ValueError):
            evaluate_rules([row], lambda _: {"id": "wrong", "rules": []})

    def test_export_explicit_pairs_with_split_and_provenance(self):
        pairs = [{"prompt": "Check sample A", "chosen": "Use evidence",
                  "rejected": "Guess", "source": "synthetic:1", "split": "train"},
                 {"prompt": "Check sample B", "chosen": "Use evidence",
                  "rejected": "Guess", "source": "synthetic:2", "split": "test"}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "train.jsonl"
            self.assertEqual(export_dpo_preferences(pairs, path), 1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), pairs[0])
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                export_dpo_preferences(pairs, path)
            for invalid in ([{**pairs[0], "chosen": "Guess"}],
                            [{**pairs[0], "source": ""}],
                            [pairs[0], {**pairs[0], "split": "test"}]):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    export_dpo_preferences(invalid, Path(directory) / "invalid.jsonl")
            self.assertFalse((Path(directory) / "invalid.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
