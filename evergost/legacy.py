"""Explicit, repeatable import of the original scripts' local tables."""


def migrate(store):
    tables = {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    before_memory = store.db.execute("SELECT COUNT(*) FROM eg_memories").fetchone()[0]
    before_observations = len(store.observations())
    memories = list(store.db.execute("SELECT * FROM memory")) if "memory" in tables else []
    feedback = list(store.db.execute("SELECT * FROM feedback")) if "feedback" in tables else []
    # Validate the entire input before adding anything. Original tables stay intact.
    for row in memories:
        if any(not isinstance(row[k], str) or not row[k].strip() for k in ("context", "decision", "source")):
            raise ValueError("Invalid legacy memory; repair or export it before migration")
    for row in feedback:
        if (row["accepted"] not in (0, 1) or
            any(not isinstance(row[k], str) or not row[k].strip()
                for k in ("rule", "context", "correction", "source"))):
            raise ValueError("Invalid legacy feedback; repair or export it before migration")
    for row in memories:
        store.add_memory(f"Context: {row['context']}\nDecision: {row['decision']}",
                         f"{row['source']}#legacy-memory={row['id']}", status="legacy_import")
    for row in feedback:
        store.add_observations([{"rule": row["rule"], "context": row["context"],
            "correction": row["correction"], "source": f"{row['source']}#legacy-feedback={row['id']}",
            "polarity": "support" if row["accepted"] else "oppose", "kind": "legacy_import",
            "reason": "Imported from the prototype; explicit review required."}])
    return {"memories_added": store.db.execute("SELECT COUNT(*) FROM eg_memories").fetchone()[0] - before_memory,
            "observations_added": len(store.observations()) - before_observations,
            "preferences_automatically_confirmed": 0}
