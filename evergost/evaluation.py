"""Offline evaluation helpers; software scores are not proof of personal fidelity.

Cases contain id, group_id, created_at (UTC), task and expected_rules. A prediction
is {"id": ..., "rules": [...], "probabilities": {rule: probability}}; probabilities
are optional. Missing predictions count as incorrect exact matches. Brier scores
are reported only for complete, comparable probability matrices.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _rules(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list of strings")
    rules = [_text(rule, label) for rule in value]
    if len(set(rules)) != len(rules):
        raise ValueError(f"{label} contains duplicate rules")
    return rules


def _utc(value):
    _text(value, "created_at")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("created_at must be an ISO timestamp in UTC") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("created_at must include a UTC timezone")
    return parsed


def validate_cases(cases):
    """Return defensive copies and reject malformed or duplicate case IDs."""
    if not isinstance(cases, list):
        raise ValueError("Cases must be a list")
    result, seen = [], set()
    required = {"id", "group_id", "created_at", "task", "expected_rules"}
    for case in cases:
        if not isinstance(case, dict) or not required <= case.keys():
            raise ValueError("Each case needs id, group_id, created_at, task, expected_rules")
        for field in ("id", "group_id", "task"):
            _text(case[field], field)
        if case["id"] in seen:
            raise ValueError("Duplicate case ID")
        seen.add(case["id"])
        timestamp = _utc(case["created_at"])
        clean = {key: case[key] for key in required}
        clean["created_at"] = timestamp.isoformat().replace("+00:00", "Z")
        clean["expected_rules"] = _rules(case["expected_rules"], "expected_rules")
        if "objection" in case:
            clean["objection"] = _text(case["objection"], "objection")
        result.append(clean)
    return result


def load_cases(path):
    """Load a JSON array or JSONL file, bounded to 20 MiB."""
    with Path(path).open("rb") as stream:
        data = stream.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("Evaluation file exceeds 20 MiB")
    try:
        text = data.decode("utf-8-sig")
        if Path(path).suffix.lower() == ".jsonl":
            cases = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            cases = json.loads(text)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid evaluation JSON") from exc
    return validate_cases(cases)


def chronological_split(cases, train_fraction=0.7):
    """Keep whole conversations together and require nonoverlapping time ranges.

    The closest whole-group boundary to the desired sample fraction is used.
    Overlapping group intervals are rejected instead of hiding temporal leakage.
    """
    if (isinstance(train_fraction, bool) or not isinstance(train_fraction, (int, float))
            or not math.isfinite(train_fraction) or not 0 < train_fraction < 1):
        raise ValueError("train_fraction must be between zero and one")
    cases = validate_cases(cases)
    grouped = defaultdict(list)
    for case in cases:
        grouped[case["group_id"]].append(case)
    if len(grouped) < 2:
        raise ValueError("At least two independent groups are required")
    groups = sorted(grouped.values(), key=lambda rows: min(_utc(c["created_at"]) for c in rows))
    previous_end = None
    for group in groups:
        start = min(_utc(case["created_at"]) for case in group)
        end = max(_utc(case["created_at"]) for case in group)
        if previous_end is not None and start <= previous_end:
            raise ValueError("Group time ranges overlap; chronological separation is ambiguous")
        previous_end = end
    cumulative, boundaries = 0, []
    for index, group in enumerate(groups[:-1], 1):
        cumulative += len(group)
        boundaries.append((abs(cumulative - len(cases) * train_fraction), index))
    boundary = min(boundaries)[1]
    order = lambda case: (_utc(case["created_at"]), case["id"])
    train = sorted((case for group in groups[:boundary] for case in group), key=order)
    test = sorted((case for group in groups[boundary:] for case in group), key=order)
    return train, test


def _predictions(predictions, known_ids):
    if not isinstance(predictions, list):
        raise ValueError("Predictions must be a list")
    result = {}
    for item in predictions:
        if not isinstance(item, dict) or not {"id", "rules"} <= item.keys():
            raise ValueError("Each prediction needs id and rules")
        identifier = _text(item["id"], "prediction id")
        if identifier in result or identifier not in known_ids:
            raise ValueError("Duplicate or unknown prediction ID")
        clean = {"id": identifier, "rules": _rules(item["rules"], "predicted rules")}
        if "probabilities" in item:
            probabilities = item["probabilities"]
            if not isinstance(probabilities, dict):
                raise ValueError("probabilities must map rule names to numbers")
            for rule, probability in probabilities.items():
                _text(rule, "probability rule")
                if (isinstance(probability, bool) or not isinstance(probability, (int, float))
                        or not math.isfinite(probability) or not 0 <= probability <= 1):
                    raise ValueError("Probabilities must be finite numbers from zero to one")
            clean["probabilities"] = dict(probabilities)
        result[identifier] = clean
    return result


def score_predictions(cases, predictions):
    """Score multilabel decisions; do not infer general cognitive similarity."""
    cases = validate_cases(cases)
    if not cases:
        raise ValueError("Cannot evaluate an empty dataset")
    by_id = _predictions(predictions, {case["id"] for case in cases})
    labels, missing, tp, fp, fn, exact = set(), [], 0, 0, 0, 0
    for case in cases:
        expected = set(case["expected_rules"])
        prediction = by_id.get(case["id"])
        predicted = set(prediction["rules"]) if prediction else set()
        if prediction is None:
            missing.append(case["id"])
        else:
            exact += predicted == expected
            labels.update(prediction.get("probabilities", {}))
        labels.update(expected | predicted)
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
    # Undefined multilabel ratios use zero. Exact match separately captures a
    # correctly predicted empty set; silence must not create perfect micro F1.
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
    brier, brier_values = None, 0
    calibration_status = "probabilities_not_complete"
    if not labels:
        calibration_status = "no_labels"
    elif not missing and all(set(p.get("probabilities", {})) == labels for p in by_id.values()):
        squared_errors = [
            (by_id[case["id"]]["probabilities"][label] - float(label in case["expected_rules"])) ** 2
            for case in cases for label in sorted(labels)
        ]
        brier_values = len(squared_errors)
        brier = sum(squared_errors) / brier_values
        calibration_status = "complete"
    return {
        "n_samples": len(cases), "n_predictions": len(by_id),
        "missing_predictions": len(missing), "missing_prediction_ids": missing,
        "accuracy": exact / len(cases), "exact_match": exact / len(cases),
        "micro_precision": precision, "micro_recall": recall, "micro_f1": f1,
        "zero_division": 0,
        "true_positives": tp, "false_positives": fp, "false_negatives": fn,
        "brier_score": brier, "brier_n_values": brier_values,
        "calibration_status": calibration_status,
        "interpretation": "Scores describe these cases only; personal fidelity is not established.",
    }


def compare_predictions(cases, generic, personalized):
    """Compare two predictions on the same held-out cases."""
    baseline = score_predictions(cases, generic)
    adapted = score_predictions(cases, personalized)
    delta = {key: adapted[key] - baseline[key] for key in ("accuracy", "micro_f1")}
    # Different probability vocabularies produce noncomparable Brier means.
    generic_labels = set().union(*(set(p.get("probabilities", {})) for p in generic))
    personalized_labels = set().union(*(set(p.get("probabilities", {})) for p in personalized))
    delta["brier_score"] = (adapted["brier_score"] - baseline["brier_score"]
                            if generic_labels == personalized_labels
                            and adapted["brier_score"] is not None
                            and baseline["brier_score"] is not None else None)
    return {"generic": baseline, "personalized": adapted, "delta": delta}


def evaluate_rules(cases, predictor: Callable):
    """Call a predictor without exposing expected labels or objection annotations."""
    cases = validate_cases(cases)
    predictions = []
    for case in cases:
        visible = {key: case[key] for key in ("id", "group_id", "created_at", "task")}
        answer = predictor(visible)
        if isinstance(answer, list):
            answer = {"rules": answer}
        if not isinstance(answer, dict) or "rules" not in answer:
            raise ValueError("Predictor must return rules or an object containing rules")
        if "id" in answer and answer["id"] != case["id"]:
            raise ValueError("Predictor returned a different case ID")
        predictions.append({**answer, "id": case["id"]})
    return {"predictions": predictions, "metrics": score_predictions(cases, predictions)}


def export_dpo_preferences(rows, path, *, split="train"):
    """Export explicit preference pairs as JSONL without training any model.

    Source and split are retained for audit. The same prompt cannot occur in
    multiple splits. The output must be a new file, avoiding silent replacement.
    """
    allowed_splits = {"train", "validation", "test"}
    if split not in allowed_splits or not isinstance(rows, list):
        raise ValueError("Expected a list and a train/validation/test split")
    validated, prompt_splits = [], {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Preference pairs must be objects")
        clean = {key: _text(row.get(key), key)
                 for key in ("prompt", "chosen", "rejected", "source", "split")}
        if clean["split"] not in allowed_splits:
            raise ValueError("Unknown preference split")
        if clean["chosen"].strip() == clean["rejected"].strip():
            raise ValueError("chosen and rejected must differ")
        prompt = " ".join(clean["prompt"].split())
        if prompt in prompt_splits and prompt_splits[prompt] != clean["split"]:
            raise ValueError("The same prompt appears in multiple splits")
        prompt_splits[prompt] = clean["split"]
        if clean["split"] == split:
            validated.append(clean)
    if not validated:
        raise ValueError("No explicit preference pairs for the selected split")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        target.chmod(0o600)
        for row in validated:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(validated)
