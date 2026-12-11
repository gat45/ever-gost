"""Automatic process metrics and separately observed user quality ratings."""
import json
from collections import Counter
from datetime import datetime, timezone

from .goals import bounded_text, canonical

DIMENSIONS = ("goal", "evidence", "novelty", "usefulness")


def _schema(store):
    # Initialize the run table if this is a fresh database. No model is called.
    from .workflow import Runner
    Runner(store)
    with store.db:
        store.db.execute("""CREATE TABLE IF NOT EXISTS eg_run_reviews(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL REFERENCES eg_runs(id) ON DELETE CASCADE,
            cohort TEXT NOT NULL, scores TEXT NOT NULL, source TEXT NOT NULL,
            created_at TEXT NOT NULL)""")


def _scores(value):
    if not isinstance(value, dict) or set(value) != set(DIMENSIONS):
        raise ValueError("Rate goal, evidence, novelty and usefulness separately")
    if any(type(x) is not int or not 0 <= x <= 4 for x in value.values()):
        raise ValueError("Each user rating must be an integer from 0 to 4")
    return value


def review_run(store, run_id, scores, cohort, source):
    """Record an explicit user rating; no model can approve its own quality."""
    scores = canonical(_scores(scores))
    run_id = bounded_text(run_id, "run id", 128)
    cohort = bounded_text(cohort, "evaluation cohort", 128)
    source = bounded_text(source, "source", 512)
    _schema(store)
    with store.db:
        row = store.db.execute("SELECT state,data_json FROM eg_runs WHERE id=?", (run_id,)).fetchone()
        if row is None or row["state"] not in ("completed", "needs_review"):
            raise ValueError("Only a finished run can be rated")
        results = json.loads(row["data_json"])["results"]
        if not results.get("revision", results.get("engine", {})).get("answer"):
            raise ValueError("The finished run contains no answer to rate")
        now = datetime.now(timezone.utc).isoformat()
        # Acquire the write lock before reading the last rating. Repeating the
        # current rating is idempotent; returning to an older rating is a new event.
        store.db.execute("UPDATE eg_runs SET updated_at=updated_at WHERE id=?", (run_id,))
        latest = store.db.execute("""SELECT id,cohort,scores,source FROM eg_run_reviews
            WHERE run_id=? ORDER BY id DESC LIMIT 1""", (run_id,)).fetchone()
        if latest and (latest["cohort"],latest["scores"],latest["source"]) == (cohort,scores,source):
            ident = latest["id"]
        else:
            ident = store.db.execute("""INSERT INTO eg_run_reviews
                (run_id,cohort,scores,source,created_at) VALUES(?,?,?,?,?)""",
                (run_id, cohort, scores, source, now)).lastrowid
    return {"review_id": ident, "run_id": run_id, "status": "user_rating",
            "cohort": cohort, "scores": json.loads(scores)}


def run_metrics(data):
    """Structural measurements, not assessments of factual or cognitive quality."""
    results = data.get("results", {})
    engine = results.get("revision", results.get("engine", {}))
    retrieved = {r["url"] for r in data.get("sources", [])}
    citations = set(engine.get("citations", []))
    recheck = results.get("recheck")
    stages = data.get("profile_versions", [])
    models = sorted({item["model"] for item in stages
                     if isinstance(item.get("model"), str) and item["model"]})
    identity_complete = bool(stages) and all(isinstance(item.get("model"), str) and item["model"]
                                              for item in stages)
    versions = sorted({item["version"] for item in data.get("profile_versions", [])
                       if type(item.get("version")) is int})
    return {"model_calls": data.get("calls_used", 0), "retrieved_sources": len(retrieved),
            "source_errors": len(data.get("source_errors", [])),
            "cited_retrieved_sources": len(citations & retrieved),
            "all_citations_retrieved": citations <= retrieved,
            "has_answer": bool(engine.get("answer")),
            "revision": "revision" in results,
            "recheck_completed": recheck is not None,
            "unresolved_recheck": recheck.get("needs_revision") if recheck is not None else None,
            "verdict": results.get("governance", {}).get("verdict"),
            "models": models, "model_identity_complete": identity_complete, "profile_versions": versions,
            "quality_status": "not_measured_by_process_metrics"}


def _means(rows):
    if not rows:
        return None
    return {k: round(sum(row["scores"][k] for row in rows) / len(rows), 4) for k in DIMENSIONS}


def progress_report(store, scope="global", cohort=None, window=5):
    """Descriptive longitudinal results, never count missing human ratings as wins."""
    scope = bounded_text(scope, "scope", 256)
    if cohort is not None:
        cohort = bounded_text(cohort, "cohort", 128)
    if type(window) is not int or not 3 <= window <= 30:
        raise ValueError("Window must contain 3 to 30 rated runs")
    _schema(store)
    runs = list(store.db.execute("""SELECT id,state,data_json,created_at FROM eg_runs
        WHERE scope=? ORDER BY created_at DESC,id DESC LIMIT 500""", (scope,)))
    by_id = {r["id"]: run_metrics(json.loads(r["data_json"])) for r in runs}
    states = Counter(r["state"] for r in runs)
    finished = [by_id[r["id"]] for r in runs if r["state"] in ("completed", "needs_review")]
    review_rows = store.db.execute("""SELECT v.* FROM eg_run_reviews v
        JOIN eg_runs r ON r.id=v.run_id WHERE r.scope=?
        AND v.id=(SELECT MAX(id) FROM eg_run_reviews WHERE run_id=v.run_id)
        ORDER BY v.id DESC""", (scope,))
    ratings = []
    for row in review_rows:
        if row["run_id"] not in by_id or (cohort is not None and row["cohort"] != cohort):
            continue
        ratings.append({"run_id": row["run_id"], "cohort": row["cohort"],
                        "scores": json.loads(row["scores"]), "source": row["source"],
                        "rated_at": row["created_at"],
                        "models": by_id[row["run_id"]]["models"],
                        "model_identity_complete": by_id[row["run_id"]]["model_identity_complete"]})
    delta = None
    comparison_status = "insufficient_comparable_user_ratings"
    latest, previous = ratings[:window], ratings[window:2*window]
    if len(latest) == len(previous) == window:
        pair = latest + previous
        cohorts = {r["cohort"] for r in pair}
        models = {tuple(r["models"]) for r in pair}
        if (len(cohorts) == len(models) == 1 and len(next(iter(models))) == 1
                and all(r["model_identity_complete"] for r in pair)):
            a, b = _means(latest), _means(previous)
            delta = {k: round(a[k]-b[k], 4) for k in DIMENSIONS}
            comparison_status = "descriptive_same_cohort_and_model"
        else:
            comparison_status = "mixed_cohort_or_model"
    return {"scope": scope, "cohort": cohort, "runs_in_window": len(runs),
            "run_state_counts": dict(states),
            "process": {"finished_runs": len(finished),
                        "accepted": sum(r["verdict"] == "ACCEPT" for r in finished),
                        "revised": sum(r["revision"] for r in finished),
                        "rechecked": sum(r["recheck_completed"] for r in finished),
                        "source_errors": sum(r["source_errors"] for r in finished),
                        "model_calls": sum(r["model_calls"] for r in finished)},
            "human_quality": {"rated_runs": len(ratings), "mean_scores": _means(ratings),
                              "recent": ratings[:window], "window": window,
                              "comparison_status": comparison_status, "recent_minus_previous": delta},
            "learning_improvement_status": "not_independently_established",
            "note": "Process counts are automatic, not factual accuracy. Ratings describe user-reviewed cases; different tasks, models or sampling may explain changes. No claim of causal improvement."}
