"""Private, immutable reaction records and conservative evaluation.

A prediction is frozen before its label is disclosed. A later observation is a
new file, so an original prediction is never replaced. Hashes detect inconsistent
records; they do not prove that a caller hid labels or identify a human rater.
No unknown answer, synthetic fixture, or model's confidence establishes fidelity.
"""
from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path


MAX_RECORD_BYTES = 8 * 1024 * 1024
_RESPONSE_FIELDS = {
    "request_id", "abstain", "likely_reply", "evidence_ids", "objections",
    "next_actions", "explorations", "uncertainties",
}
_LEAKAGE_FIELDS = {
    "expected_reply", "actual_reply", "gold_reply", "expected_reaction",
    "actual_reaction", "ground_truth", "expected_rules",
}


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _text(value, label, maximum=100000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{label} must be a non-empty bounded string")
    return value


def _utc(value, label):
    _text(value, label, 64)
    if "T" not in value:
        raise ValueError(f"{label} must be an ISO timestamp in UTC")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} must be an ISO timestamp in UTC") from exc
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must include a UTC timezone")
    return result


def _encoded(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Record must contain finite JSON values") from exc
    if len(encoded) > MAX_RECORD_BYTES:
        raise ValueError("Reaction record exceeds 8 MiB")
    return encoded


def _hash(value):
    return hashlib.sha256(_encoded(value)).hexdigest()


def _copy(value):
    return json.loads(_encoded(value).decode("utf-8"))


def _reject_label_fields(value):
    if isinstance(value, dict):
        if _LEAKAGE_FIELDS.intersection(value):
            raise ValueError("Prediction input includes a disclosed label field")
        for item in value.values():
            _reject_label_fields(item)
    elif isinstance(value, list):
        for item in value:
            _reject_label_fields(item)


def _canonical_prediction(request, prediction):
    from .reactions import validate_reaction
    if not isinstance(request, dict) or not isinstance(prediction, dict):
        raise ValueError("Prepared request and validated prediction must be objects")
    _reject_label_fields(request)
    _reject_label_fields(prediction)
    if not _RESPONSE_FIELDS <= prediction.keys():
        raise ValueError("Prediction is missing response fields")
    model = _text(prediction.get("model"), "prediction.model", 256)
    raw = {key: prediction[key] for key in _RESPONSE_FIELDS}
    canonical = validate_reaction(request, raw, model=model)
    if canonical != prediction:
        raise ValueError("Prediction differs from its validated request and provenance")
    return canonical


def _seal(body):
    return {**body, "integrity_sha256": _hash(body)}


def _check_seal(record):
    if not isinstance(record, dict) or "integrity_sha256" not in record:
        raise ValueError("Record is missing its integrity hash")
    body = {key: value for key, value in record.items() if key != "integrity_sha256"}
    if record["integrity_sha256"] != _hash(body):
        raise ValueError("Record integrity hash does not match")
    return body


def _write_new(path, record):
    # Serialize and validate before touching the destination. O_EXCL both avoids
    # overwrite and refuses symlinks; mode 0600 applies at creation on POSIX.
    raw = _encoded(record) + b"\n"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def freeze_prediction(path, request, prediction, case_id, predicted_at=None,
                      *, label_disclosed_before_prediction=False):
    """Freeze a validated prediction to a new private JSON file.

    ``label_disclosed_before_prediction=False`` is a caller declaration, not a
    measured guarantee. Do not pass an answer or expected labels in the request.
    ``predicted_at`` may identify earlier completion, but the local ``frozen_at``
    still governs when a subsequent label may be recorded.
    """
    if label_disclosed_before_prediction is not False:
        raise ValueError("A blind prediction cannot use an already disclosed label")
    request, prediction = _copy(request), _copy(prediction)
    canonical = _canonical_prediction(request, prediction)
    frozen_at = _now()
    predicted_at = frozen_at if predicted_at is None else predicted_at
    if _utc(predicted_at, "predicted_at") > _utc(frozen_at, "frozen_at"):
        raise ValueError("Prediction timestamp is after the freeze")
    record = _seal({
        "schema_version": 1,
        "kind": "reaction_prediction",
        "case_id": _text(case_id, "case_id", 256),
        "predicted_at": predicted_at,
        "frozen_at": frozen_at,
        "label_disclosed_before_prediction": False,
        "blindness": "caller_declared_not_independently_verified",
        "request": request,
        "prediction": canonical,
    })
    _validate_record(record)
    _write_new(path, record)
    return record


def _validate_assessment(assessment, actual, recorded_at):
    if assessment is None:
        return None
    keys = {"rater_type", "rater_id", "agreement", "source", "assessed_at"}
    if not isinstance(assessment, dict) or set(assessment) != keys:
        raise ValueError("Assessment needs explicit human rater, agreement, source and time")
    if assessment["rater_type"] != "human" or type(assessment["agreement"]) is not bool:
        raise ValueError("Semantic agreement requires an explicitly declared human assessment")
    _text(assessment["rater_id"], "assessment.rater_id", 256)
    _text(assessment["source"], "assessment.source", 4000)
    when = _utc(assessment["assessed_at"], "assessment.assessed_at")
    if not _utc(actual["observed_at"], "actual.observed_at") <= when <= _utc(recorded_at, "recorded_at"):
        raise ValueError("Human assessment must follow label disclosure and precede recording")
    return assessment


def _validate_record(record):
    body = _check_seal(record)
    if type(body.get("schema_version")) is not int or body["schema_version"] != 1:
        raise ValueError("Unsupported reaction record schema")
    if body.get("kind") == "reaction_prediction":
        keys = {"schema_version", "kind", "case_id", "predicted_at", "frozen_at",
                "label_disclosed_before_prediction", "blindness", "request", "prediction"}
        if set(body) != keys:
            raise ValueError("Unexpected prediction record fields")
        _text(body["case_id"], "case_id", 256)
        if body["label_disclosed_before_prediction"] is not False:
            raise ValueError("Prediction label was already disclosed")
        if body["blindness"] != "caller_declared_not_independently_verified":
            raise ValueError("Unsupported blindness claim")
        if _utc(body["predicted_at"], "predicted_at") > _utc(body["frozen_at"], "frozen_at"):
            raise ValueError("Prediction timestamp is after the freeze")
        _canonical_prediction(body["request"], body["prediction"])
        return record
    if body.get("kind") != "reaction_observation":
        raise ValueError("Unknown reaction record kind")
    keys = {"schema_version", "kind", "prediction_record", "actual", "assessment", "recorded_at"}
    if set(body) != keys:
        raise ValueError("Unexpected observation record fields")
    frozen = body["prediction_record"]
    if not isinstance(frozen, dict) or frozen.get("kind") != "reaction_prediction":
        raise ValueError("An observation must refer to an original frozen prediction")
    _validate_record(frozen)
    actual = body["actual"]
    if not isinstance(actual, dict) or set(actual) != {"reply", "source", "observed_at", "created_at"}:
        raise ValueError("Actual reply needs text, provenance and timestamps")
    _text(actual["reply"], "actual.reply")
    _text(actual["source"], "actual.source", 4000)
    observed = _utc(actual["observed_at"], "actual.observed_at")
    recorded = _utc(body["recorded_at"], "recorded_at")
    if not _utc(frozen["frozen_at"], "frozen_at") <= observed <= recorded:
        raise ValueError("Label disclosure must follow the freeze and precede recording")
    if actual["created_at"] is not None and _utc(actual["created_at"], "actual.created_at") > observed:
        raise ValueError("Actual reply cannot be created after it was observed")
    _validate_assessment(body["assessment"], actual, body["recorded_at"])
    if (frozen["prediction"]["abstain"] and body["assessment"] is not None
            and body["assessment"]["agreement"]):
        raise ValueError("An abstention cannot receive positive reaction agreement")
    return record


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_nonfinite(value):
    raise ValueError("Non-finite JSON value")


def load_record(path):
    """Read and validate one bounded JSON record, rejecting duplicate JSON keys."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_RECORD_BYTES + 1)
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("Reaction record exceeds 8 MiB")
    try:
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_constant=_reject_nonfinite)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid reaction record JSON") from exc
    return _validate_record(record)


def attach_actual(prediction_path, output_path, actual_reply, source, observed_at=None,
                  *, actual_created_at=None, assessment=None):
    """Create a new observation file; never change the frozen prediction.

    ``observed_at`` is when the previously hidden answer was disclosed to the
    evaluator. Optional ``actual_created_at`` distinguishes an already-existing
    reply from one created after the prediction. Human assessments are explicit
    caller attestations, not authenticated identities.
    """
    frozen = load_record(prediction_path)
    if frozen["kind"] != "reaction_prediction":
        raise ValueError("Only an original frozen prediction can receive an observation")
    recorded_at = _now()
    record = _seal({
        "schema_version": 1,
        "kind": "reaction_observation",
        "prediction_record": frozen,
        "actual": {
            "reply": _text(actual_reply, "actual.reply"),
            "source": _text(source, "actual.source", 4000),
            "observed_at": recorded_at if observed_at is None else observed_at,
            "created_at": actual_created_at,
        },
        "assessment": _copy(assessment),
        "recorded_at": recorded_at,
    })
    _validate_record(record)
    _write_new(output_path, record)
    return record


def _normalise(text):
    # Preserve case, spelling and punctuation. This is literal agreement,
    # not semantic similarity and not a calibrated model of personal behavior.
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n")).strip()


def _stats(rows):
    observed = [row for row in rows if row["actual"] is not None]
    answered = [row for row in rows if not row["prediction"]["abstain"]]
    semantic = [row for row in observed if row["assessment"] is not None]
    exact = [not row["prediction"]["abstain"] and
             _normalise(row["prediction"]["likely_reply"]) == _normalise(row["actual"]["reply"])
             for row in observed]
    return {
        "predictions": len(rows),
        "pending": len(rows) - len(observed),
        "observed": len(observed),
        "abstentions": len(rows) - len(answered),
        "coverage": len(answered) / len(rows) if rows else None,
        "exact_text_matches": sum(exact),
        "exact_text_agreement": sum(exact) / len(exact) if exact else None,
        "declared_human_assessments": len(semantic),
        "semantic_agreement": (sum(row["assessment"]["agreement"] for row in semantic) / len(semantic)
                               if semantic else None),
    }


def evaluate_records(records):
    """Evaluate latest records only; unknown replies remain pending, never wins.

    Exactly one generic and/or personalized prediction is allowed per case.
    Same-case predictions must bind the same raw situation. A caller must choose
    the observation OR its original frozen record, not supply both as samples.
    """
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    rows, seen, by_case, ids = [], set(), {}, set()
    for record in records:
        _validate_record(record)
        frozen = record if record["kind"] == "reaction_prediction" else record["prediction_record"]
        prediction = frozen["prediction"]
        case_id, personalized = frozen["case_id"], prediction["personalized"]
        key = (case_id, personalized)
        if key in seen or prediction["request_id"] in ids:
            raise ValueError("Duplicate case variant or request ID")
        seen.add(key)
        ids.add(prediction["request_id"])
        row = {"case_id": case_id, "prediction": prediction,
               "actual": record.get("actual"), "assessment": record.get("assessment"),
               "frozen_at": frozen["frozen_at"]}
        previous = by_case.setdefault(case_id, {})
        if previous and next(iter(previous.values()))["prediction"]["situation_sha256"] != prediction["situation_sha256"]:
            raise ValueError("Same-case variants use different raw situations")
        if row["actual"] is not None:
            for other in previous.values():
                if other["actual"] is not None and other["actual"]["reply"] != row["actual"]["reply"]:
                    raise ValueError("Same-case variants contain different actual replies")
        previous[personalized] = row
        rows.append(row)
    pairs = [variants for variants in by_case.values() if set(variants) == {False, True}]
    complete_pairs = [pair for pair in pairs if all(row["actual"] is not None for row in pair.values())]
    semantic_pairs = [pair for pair in complete_pairs if all(row["assessment"] is not None for row in pair.values())]
    exact_delta = None
    semantic_delta = None
    if complete_pairs:
        exact_delta = (_stats([pair[True] for pair in complete_pairs])["exact_text_agreement"] -
                       _stats([pair[False] for pair in complete_pairs])["exact_text_agreement"])
    if semantic_pairs:
        semantic_delta = (_stats([pair[True] for pair in semantic_pairs])["semantic_agreement"] -
                          _stats([pair[False] for pair in semantic_pairs])["semantic_agreement"])
    timing = {"prospective": 0, "retrospective_blind": 0, "unknown": 0}
    for row in rows:
        actual = row["actual"]
        if actual is None:
            continue
        created = actual["created_at"]
        label = "unknown" if created is None else (
            "retrospective_blind" if _utc(created, "created_at") < _utc(row["frozen_at"], "frozen_at") else "prospective")
        timing[label] += 1
    return {
        "schema_version": 1,
        "cases": len(by_case),
        "overall": _stats(rows),
        "generic": _stats([row for row in rows if not row["prediction"]["personalized"]]),
        "personalized": _stats([row for row in rows if row["prediction"]["personalized"]]),
        "paired": {"pairs": len(pairs), "complete_pairs": len(complete_pairs),
                   "pending_pairs": len(pairs) - len(complete_pairs),
                   "unpaired_cases": len(by_case) - len(pairs),
                   "exact_text_agreement_delta": exact_delta,
                   "semantic_agreement_delta": semantic_delta},
        "response_timing": timing,
        "fidelity_status": "not_established",
        "interpretation": (
            "These records describe only the supplied cases. Pending answers are unscored. "
            "Exact text agreement is literal, not cognitive fidelity. Blindness, timestamps "
            "and human identity are local caller declarations, not independently certified. "
            "History snapshots must exclude the target reply and future material; this scorer "
            "does not verify training or retrieval isolation."
        ),
    }
