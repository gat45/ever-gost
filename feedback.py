"""Local, user-confirmed preference learning. No personal data bundled."""
import argparse
import sqlite3
import math
from pathlib import Path

def connect(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY, rule TEXT NOT NULL,
        context TEXT NOT NULL, correction TEXT NOT NULL,
        accepted INTEGER NOT NULL CHECK(accepted IN (0,1)),
        source TEXT NOT NULL)""")
    return db

def learn(db, rule, context, correction, accepted, source):
    if not all(x.strip() for x in (rule, context, correction, source)):
        raise ValueError("Explicit rule, context, correction and provenance required")
    with db:
        db.execute("INSERT INTO feedback(rule,context,correction,accepted,source) VALUES(?,?,?,?,?)",
                   (rule,context,correction,int(accepted),source))

def preferences(db):
    rows = db.execute("SELECT rule, SUM(accepted), COUNT(*) FROM feedback GROUP BY rule").fetchall()
    return sorted([{"rule":r,"support":n,"score":(a+1)/(n+2)} for r,a,n in rows],
                  key=lambda x: (x["score"],x["support"]),reverse=True)

def policy(db, minimum_support=3, threshold=.75):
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
    sub.add_parser("policy")
    sub.add_parser("inspect")
    a=sub.add_parser("forget")
    a.add_argument("id",type=int)
    args=p.parse_args()
    with connect(args.db) as db:
        if args.cmd=="learn":
            learn(db,args.rule,args.context,args.correction,args.accepted,args.source)
        elif args.cmd=="forget":
            db.execute("DELETE FROM feedback WHERE id=?",(args.id,))
        elif args.cmd=="inspect":
            for row in db.execute("SELECT * FROM feedback"):
                print(row)
        else:
            for row in preferences(db):
                print(row)

if __name__=="__main__":
    main()
