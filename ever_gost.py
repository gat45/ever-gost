"""Ever-Gost: local memory and feedback prototype (Python 3.10+)."""
import argparse
from contextlib import closing
import os
import sqlite3
import re
import unicodedata
from pathlib import Path

def tokens(text):
    if not isinstance(text, str):
        raise ValueError("Search text must be a string")
    normalized = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                         if not unicodedata.combining(c))
    return set(re.findall(r"\w+", normalized))

def open_database(path):
    """Keep the old database format and restrict newly created files to the owner."""
    filename = os.fspath(path)
    if not isinstance(filename, str) or not filename:
        raise ValueError("Database path must be a non-empty string or Path")
    if filename != ":memory:":
        target = Path(filename).expanduser()
        if target.is_symlink():
            raise ValueError("The database path must not be a symbolic link")
        try:
            descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        filename = str(target)
    db = sqlite3.connect(filename, timeout=15)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    return db

def connect(path):
    db = open_database(path)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY, context TEXT NOT NULL, decision TEXT NOT NULL, source TEXT NOT NULL)")
        return db
    except sqlite3.Error:
        db.close()
        raise

def recall(db, query, limit=5):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer between 1 and 1000")
    q = tokens(query)
    if not q:
        return []
    rows = db.execute("SELECT id, context, decision, source FROM memory").fetchall()
    scored = []
    for row in rows:
        terms = tokens(row[1] + " " + row[2])
        scored.append((len(q & terms) / max(1, len(q | terms)), row))
    return [r for score, r in sorted(scored, key=lambda item: (item[0], item[1][0]), reverse=True)
            if score > 0][:limit]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=str(Path.home() / ".ever-gost.sqlite"))
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("learn")
    a.add_argument("context")
    a.add_argument("decision")
    a.add_argument("--source", required=True)
    a = sub.add_parser("recall")
    a.add_argument("query")
    a.add_argument("--limit", type=int, default=5)
    a = sub.add_parser("forget")
    a.add_argument("id", type=int)
    args = p.parse_args()
    try:
        with closing(connect(args.db)) as db, db:
            if args.cmd == "learn":
                if not all(value.strip() for value in (args.context, args.decision, args.source)):
                    raise ValueError("Context, decision and source must not be empty")
                db.execute("INSERT INTO memory(context,decision,source) VALUES(?,?,?)", (args.context,args.decision,args.source))
            elif args.cmd == "forget":
                if args.id < 1:
                    raise ValueError("Memory id must be positive")
                db.execute("DELETE FROM memory WHERE id=?", (args.id,))
            else:
                for row in recall(db,args.query,args.limit):
                    print(row)
    except (ValueError, sqlite3.Error, OSError) as exc:
        p.error(str(exc))

if __name__ == "__main__":
    main()

