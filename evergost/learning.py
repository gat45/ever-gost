"""Explicit experience feedback for contextual learning, not model training."""
import json

from .goals import bounded_text, canonical, is_project_scope
from .memory import _tokens
from .associative import associative_recall
from .transfer import transferable_methods

KIND = "strategy_feedback"
STATUS = "user_feedback"
OUTCOMES = ("useful", "mixed", "failed", "unresolved")


def _event(situation, method, outcome, lesson):
    if not isinstance(outcome, str) or outcome not in OUTCOMES:
        raise ValueError("Invalid reported outcome")
    value = {"situation": bounded_text(situation, "situation", 1500),
             "method": bounded_text(method, "method", 1500),
             "outcome": outcome,
             "lesson": bounded_text(lesson, "lesson", 2000)}
    if len(canonical(value).encode("utf-8")) > 6000:
        raise ValueError("Feedback exceeds the byte budget")
    return value


def record_feedback(store, *, scope, situation, method, outcome, lesson, source):
    """Only for explicit human reports; no automatic confirmation or promotion."""
    if scope != "global" and not is_project_scope(scope):
        raise ValueError("Feedback requires global or an explicit project:<id> scope")
    event = _event(situation, method, outcome, lesson)
    source = bounded_text(source, "source", 512)
    ident = store.add_memory(canonical(event), source, KIND, scope, STATUS)
    return {"id": ident, "scope": scope, "status": STATUS, "outcome": outcome}


def relevant_feedback(store, query, scope="global", limit=3):
    """Keep provenance, competing outcomes and project boundaries intact."""
    if not isinstance(query, str) or not isinstance(scope, str):
        raise ValueError("Query and scope must be text")
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError("Feedback limit must be between 1 and 8")
    q = _tokens(query)
    matches = []
    for row in store.db.execute(
        """SELECT * FROM eg_memories WHERE kind=? AND status=?
           AND scope IN (?,?) ORDER BY id DESC LIMIT 500""",
        (KIND, STATUS, "global", scope),
    ):
        row = dict(row)
        try:
            event = json.loads(row["content"])
            if not isinstance(event, dict) or set(event) != {"situation", "method", "outcome", "lesson"}:
                continue
            if _event(**event) != event:
                continue
        except (ValueError, TypeError, RecursionError):
            continue
        overlap = len(q & _tokens(event["situation"] + " " + event["method"] + " " + event["lesson"]))
        project_match = scope != "global" and row["scope"] == scope
        if not project_match and not overlap:
            continue
        row["feedback"] = event
        matches.append((overlap, project_match, row["id"], row))
    matches.sort(key=lambda item: item[:3], reverse=True)
    return [item[3] for item in matches[:limit]]


def research_memory(store, query, scope, limit=5):
    """Reserve bounded context for feedback, without duplicating ordinary recall."""
    lessons = relevant_feedback(store, query, scope, min(3, limit))
    transfers = transferable_methods(store, query, scope, limit=1) if limit > 1 else []
    # Keep a slot for ordinary evidence rather than letting lessons crowd it out.
    if transfers and len(lessons) >= limit - 1:
        lessons = lessons[:max(0, limit-2)]
    ordinary = associative_recall(store, query, scope, limit=limit)
    return (lessons + transfers + ordinary)[:limit]
