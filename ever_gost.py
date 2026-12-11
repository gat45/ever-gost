"""Ever-Gost: local memory and feedback prototype (Python 3.10+)."""
import argparse
import sqlite3
import re
from pathlib import Path

def tokens(text):
    return set(re.findall(r"\w+", text.casefold()))

def connect(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY, context TEXT NOT NULL, decision TEXT NOT NULL, source TEXT NOT NULL)")
    return db

def recall(db, query, limit=5):
    q = tokens(query)
    rows = db.execute("SELECT id, context, decision, source FROM memory").fetchall()
    scored = [(len(q & tokens(r[1])) / max(1, len(q | tokens(r[1]))), r) for r in rows]
    return [r for s, r in sorted(scored, reverse=True) if s > 0][:limit]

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
    a = sub.add_parser("forget")
    a.add_argument("id", type=int)
    args = p.parse_args()
    with connect(args.db) as db:
        if args.cmd == "learn":
            db.execute("INSERT INTO memory(context,decision,source) VALUES(?,?,?)", (args.context,args.decision,args.source))
        elif args.cmd == "forget":
            db.execute("DELETE FROM memory WHERE id=?", (args.id,))
        else:
            for row in recall(db,args.query):
                print(row)

if __name__ == "__main__":
    main()
