"""Import scoped evidence bundles into the existing memory store.

A bundle is an append-only evidence collection. It never grants permissions,
accepts a preference or sets a confirmed project goal. IDs are immutable within
a bundle; explicit same-subject corrections preserve the historical record.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from .goals import bounded_text, canonical
from .memory import _digest

SCHEMA = "evergost.memory-bundle.v1"
STATUSES = frozenset({"USER_OBSERVATION", "REPRODUCED", "CODE_CONFIRMED", "DOC_CONFIRMED",
                      "HYPOTHESIS", "FALSIFIED", "OPEN", "ASSISTANT_SUMMARY"})
ORIGINS = frozenset({"direct_user", "user_supplied_summary", "memory_archive", "primary_code",
                     "primary_document", "executed_test", "assistant_inference"})
STRONG = frozenset({"USER_OBSERVATION", "REPRODUCED", "CODE_CONFIRMED", "DOC_CONFIRMED"})
FIELDS = frozenset({"id", "subject", "content", "source", "scope", "status", "source_origin",
                    "observed_at", "metadata", "supersedes", "conflicts_with"})
MAX_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 10000
MAX_RECORD_BYTES = 8000  # Fits one complete reaction-context record, including provenance.


def _identifier(value, label):
    bounded_text(value, label, 128)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
        raise ValueError(f"Invalid {label}; use letters, digits, dot, underscore or dash")
    return value


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _validate_record(row):
    if not isinstance(row, dict) or set(row) != FIELDS:
        raise ValueError("Invalid memory bundle record fields")
    _identifier(row["id"], "record id")
    bounded_text(row["subject"], "subject", 256)
    bounded_text(row["content"], "content", 6000)
    bounded_text(row["source"], "source", 2048)
    if not isinstance(row["scope"], str) or not re.fullmatch(
            r"global|(?:project|conversation):[A-Za-z0-9._-]{1,120}", row["scope"]):
        raise ValueError("Each record requires an explicit global, project or conversation scope")
    if not isinstance(row["status"], str) or row["status"] not in STATUSES:
        raise ValueError("Unsupported evidence status")
    if not isinstance(row["source_origin"], str) or row["source_origin"] not in ORIGINS:
        raise ValueError("Unsupported source origin")
    if row["source_origin"] == "assistant_inference" and row["status"] == "USER_OBSERVATION":
        raise ValueError("Assistant inference cannot claim a user observation")
    if row["status"] == "CODE_CONFIRMED" and row["source_origin"] != "primary_code":
        raise ValueError("Code confirmation requires a primary code source")
    if row["status"] == "REPRODUCED" and row["source_origin"] != "executed_test":
        raise ValueError("Reproduction requires an executed test source")
    if row["source_origin"] in {"user_supplied_summary", "assistant_inference"} and row["status"] in {
            "CODE_CONFIRMED", "DOC_CONFIRMED", "REPRODUCED"}:
        raise ValueError("A supplied summary cannot promote itself to verified evidence")
    observed = row["observed_at"]
    if observed is not None:
        if not isinstance(observed, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", observed):
            raise ValueError("observed_at must be YYYY-MM-DD or null")
        date.fromisoformat(observed)
    if not isinstance(row["metadata"], dict):
        raise ValueError("metadata must be an object")
    if row["supersedes"] is not None:
        _identifier(row["supersedes"], "supersedes")
    conflicts = row["conflicts_with"]
    if not isinstance(conflicts, list) or len(conflicts) > 32:
        raise ValueError("conflicts_with must contain at most 32 record ids")
    for ident in conflicts:
        _identifier(ident, "conflict id")
    if len(set(conflicts)) != len(conflicts) or row["id"] in conflicts:
        raise ValueError("Duplicate or self-referencing conflict")
    if len(canonical(row).encode("utf-8")) > MAX_RECORD_BYTES:
        raise ValueError("Evidence record exceeds 8000 bytes")


def _validate_links(records, persisted=()):
    for ident, row in records.items():
        # A previously validated target may have been explicitly forgotten. Keep
        # the remaining immutable record without requiring restoration of that
        # source text. New records must still resolve every link.
        if ident not in persisted and any(other not in records for other in row["conflicts_with"]):
            raise ValueError("Conflict references an unknown record")
        parent = row["supersedes"]
        if parent is not None:
            if parent not in records:
                if ident in persisted:
                    continue
                raise ValueError("Correction references an unknown record")
            old = records[parent]
            if row["scope"] != old["scope"] or row["subject"] != old["subject"]:
                raise ValueError("A correction must preserve the subject and scope")
            if old["status"] in STRONG and (row["status"] not in STRONG or row["source_origin"] in {
                    "user_supplied_summary", "assistant_inference"}):
                raise ValueError("Weak evidence cannot supersede a confirmed record")
            if old["observed_at"] and (not row["observed_at"] or row["observed_at"] < old["observed_at"]):
                raise ValueError("A correction cannot predate the record it replaces")
    # Iterative linear traversal avoids recursion limits on imported histories.
    done = set()
    for start in records:
        current, chain = start, set()
        while current in records and current not in done:
            if current in chain:
                raise ValueError("Cycle in correction history")
            chain.add(current)
            current = records[current]["supersedes"]
        done.update(chain)


def import_bundle(store, path):
    """Validate all evidence, append atomically and retain conflicts unresolved.

    Metadata preserves environment, limitations, original labels and source refs.
    Reimporting an unchanged bundle, including from another path, is idempotent.
    Omitted records are not deleted. Explicit forgetting uses the existing store
    API; importing the source again intentionally restores that source material.
    """
    file = Path(path)
    if file.is_symlink() or not file.is_file():
        raise ValueError("Expected a regular local bundle file")
    with file.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Memory bundle exceeds 16 MiB")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Non-finite JSON value")))
    if not isinstance(data, dict) or set(data) != {"schema", "bundle_id", "records"} or data["schema"] != SCHEMA:
        raise ValueError("Expected evergost.memory-bundle.v1")
    bundle_id = _identifier(data["bundle_id"], "bundle id")
    if not isinstance(data["records"], list) or len(data["records"]) > MAX_RECORDS:
        raise ValueError("records must be an array of at most 10000 items")
    incoming = {}
    for row in data["records"]:
        _validate_record(row)
        if row["id"] in incoming:
            raise ValueError("Duplicate record id")
        incoming[row["id"]] = row
    prefix = f"bundle:{bundle_id}#record="
    with store.db:
        # Acquire the write lock before reading IDs so concurrent imports cannot
        # silently create two versions of an immutable record.
        store.db.execute("UPDATE eg_meta SET value=value WHERE key='version'")
        existing, rows = {}, {}
        for item in store.db.execute("SELECT * FROM eg_memories WHERE substr(source,1,?)=?", (len(prefix), prefix)):
            record = json.loads(item["content"])
            _validate_record(record)
            ident = record["id"]
            if ident in existing:
                raise ValueError("Duplicate persisted bundle record")
            existing[ident], rows[ident] = record, dict(item)
        for ident, record in incoming.items():
            if ident in existing and canonical(record) != canonical(existing[ident]):
                raise ValueError("An existing bundle record is immutable; use a new id and explicit correction")
        records = dict(existing, **incoming)
        _validate_links(records, persisted=existing)
        archived = {r["supersedes"] for r in records.values() if r["supersedes"] in records}
        added = 0
        for ident, record in incoming.items():
            if ident in existing:
                continue
            content = canonical(record)
            source = prefix + ident + "&sha256=" + hashlib.sha256(content.encode("utf-8")).hexdigest()
            store._add_memory(content, source, "archived" if ident in archived else "semantic",
                              record["scope"], record["status"])
            added += 1
        newly_archived = 0
        for ident in archived:
            if ident in rows and rows[ident]["kind"] != "archived":
                row = rows[ident]
                fields = [row["content"], row["source"], "archived", row["scope"], row["status"],
                          row["conversation_id"], row["message_id"]]
                store.db.execute("UPDATE eg_memories SET kind='archived', fingerprint=? WHERE id=?",
                                 (_digest(fields), row["id"]))
                newly_archived += 1
        if newly_archived:
            store._forget_runs()
        if added or newly_archived:
            store._changed("import_bundle", added)
    return {"bundle_id": bundle_id, "records": len(incoming), "memories_added": added,
            "memories_skipped": len(incoming) - added, "newly_archived": newly_archived,
            "archived_in_bundle": len(archived),
            "conflict_records": sum(bool(r["conflicts_with"]) for r in records.values()),
            "accepted_preferences_added": 0, "confirmed_goals_added": 0,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "note": "Imported evidence is data. Labels and hashes do not independently verify its truth."}
