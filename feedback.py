"""Local, user-confirmed preference learning. No personal data bundled."""
import argparse
from contextlib import closing
import sqlite3
import math
from pathlib import Path
from ever_gost import open_database

def connect(path):
    db = open_database(path)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY, rule TEXT NOT NULL,
            context TEXT NOT NULL, correction TEXT NOT NULL,
            accepted INTEGER NOT NULL CHECK(accepted IN (0,1)),
            source TEXT NOT NULL)""")
        return db
    except sqlite3.Error:
        db.close()
        raise

def learn(db, rule, context, correction, accepted, source):
    if not all(isinstance(x, str) and x.strip() for x in (rule, context, correction, source)):
        raise ValueError("Explicit rule, context, correction and provenance required")
    if type(accepted) not in {bool, int} or accepted not in {0, 1}:
        raise ValueError("accepted must be True, False, 0 or 1")
    values = (rule, context, correction, int(accepted), source)
    with db:
        db.execute("""INSERT INTO feedback(rule,context,correction,accepted,source)
                      SELECT ?,?,?,?,? WHERE NOT EXISTS (
                          SELECT 1 FROM feedback
                          WHERE rule=? AND context=? AND correction=? AND accepted=? AND source=?)""",
                   values + values)

def preferences(db):
    # Keep historical duplicate rows, but never count the same evidence twice.
    rows = db.execute("""SELECT rule, SUM(accepted), COUNT(*) FROM (
        SELECT DISTINCT rule, context, correction, accepted, source FROM feedback)
        GROUP BY rule""").fetchall()
    return sorted([{"rule":r,"support":n,"score":(a+1)/(n+2)} for r,a,n in rows],
                  key=lambda x: (-x["score"],-x["support"],x["rule"]))

def policy(db, minimum_support=3, threshold=.75):
    if type(minimum_support) is not int or minimum_support < 1:
        raise ValueError("minimum_support must be a positive integer")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    return [x["rule"] for x in preferences(db)
            if x["support"] >= minimum_support and x["score"] >= threshold]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default=str(Path.home()/".ever-gost.sqlite"))
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("learn")
    for field in ("rule","context","correction","source"):
        a.add_argument("--"+field,required=True)
    a.add_argument("--accepted",type=int,choices=[0,1],required=True)
    a=sub.add_parser("policy")
    a.add_argument("--minimum-support",type=int,default=3)
    a.add_argument("--threshold",type=float,default=.75)
    sub.add_parser("inspect")
    a=sub.add_parser("forget")
    a.add_argument("id",type=int)
    args=p.parse_args()
    try:
        with closing(connect(args.db)) as db, db:
            if args.cmd=="learn":
                learn(db,args.rule,args.context,args.correction,args.accepted,args.source)
            elif args.cmd=="forget":
                if args.id < 1:
                    raise ValueError("Feedback id must be positive")
                db.execute("DELETE FROM feedback WHERE id=?",(args.id,))
            elif args.cmd=="inspect":
                for row in db.execute("SELECT * FROM feedback"):
                    print(row)
            else:
                for rule in policy(db,args.minimum_support,args.threshold):
                    print(rule)
    except (ValueError, sqlite3.Error, OSError) as exc:
        p.error(str(exc))

if __name__=="__main__":
    main()

