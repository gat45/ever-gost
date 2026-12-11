"""Explicitly shared abstract methods, never cross-project raw-memory retrieval."""
import json

from .goals import bounded_text, canonical, require_project_scope, is_project_scope
from .memory import _tokens

KIND = "transfer_method"
STATUS = "user_approved_transfer"


def _method(method, applicability, limitations, tags):
    if not isinstance(tags, list) or not 1 <= len(tags) <= 12:
        raise ValueError("Provide 1 to 12 explicit topic tags")
    value = {"method": bounded_text(method, "method", 1500),
             "applicability": bounded_text(applicability, "applicability", 1200),
             "limitations": bounded_text(limitations, "limitations", 1200),
             "tags": [bounded_text(t, "tag", 80) for t in tags]}
    if len(canonical(value).encode("utf-8")) > 5000:
        raise ValueError("Transfer method exceeds the byte budget")
    return value


def approve_transfer(store, *, scope, method, applicability, limitations, tags, source):
    """User authorizes sharing this abstract method, not the originating project."""
    require_project_scope(scope)
    value = _method(method, applicability, limitations, tags)
    ident = store.add_memory(canonical(value), bounded_text(source, "source", 512),
                             KIND, scope, STATUS)
    return {"id": ident, "scope": scope, "status": STATUS}


def transferable_methods(store, query, scope, limit=2):
    if not isinstance(query, str) or not isinstance(scope, str):
        raise ValueError("Query and scope must be text")
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("Transfer limit must be between 1 and 5")
    if not is_project_scope(scope):
        return []
    q = _tokens(query)
    matches = []
    for row in store.db.execute(
        """SELECT * FROM eg_memories WHERE kind=? AND status=?
           AND scope!=? ORDER BY id DESC LIMIT 500""", (KIND, STATUS, scope)
    ):
        row = dict(row)
        if not is_project_scope(row["scope"]):
            continue
        try:
            value = json.loads(row["content"])
            if not isinstance(value, dict) or set(value) != {"method", "applicability", "limitations", "tags"}:
                continue
            if _method(**value) != value:
                continue
        except (ValueError, TypeError, RecursionError):
            continue
        matched = q & _tokens(" ".join(value["tags"]))
        if matched:
            row["transfer"] = {"origin_scope": row["scope"], "target_scope": scope,
                               "matched_tags": sorted(matched),
                               "status": "analogy_to_validate"}
            matches.append((len(matched), row["id"], row))
    matches.sort(key=lambda item: item[:2], reverse=True)
    return [item[2] for item in matches[:limit]]
