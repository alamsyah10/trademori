"""Record sampled top-five paper books separately from the trading journal."""
from contextlib import closing
import json
import sqlite3


def imbalance(q):
    def total(side):
        if not side or any(price <= 0 or size <= 0 for price,size in side[:5]):
            raise ValueError("Depth kosong atau tidak valid")
        return sum(size for _,size in side[:5])
    bid, ask = total(q.bids), total(q.asks)
    return (bid-ask)/(bid+ask)


def record(path, sid, q):
    value = imbalance(q)
    payload = json.dumps(dict(asks=q.asks[:5],bids=q.bids[:5]),default=str)
    with closing(sqlite3.connect(path,timeout=.25)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS samples(
            session TEXT, stamp TEXT, generation INTEGER, imbalance TEXT,
            levels TEXT, UNIQUE(session,stamp))""")
        db.execute("INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?)",
                   (sid,q.stamp.isoformat(),q.generation,str(value),payload))
        db.execute("DELETE FROM samples WHERE rowid <= (SELECT max(rowid)-25000 FROM samples)")
    return value
