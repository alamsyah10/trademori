"""Audit exact JST candle slots without synthesizing missing observations."""
from collections import Counter
from datetime import datetime, time
from .model import STEP, BARS
from .strategy import WARMUP


def index_bars(bars):
    book = {}
    for bar in bars:
        if bar.time in book:
            raise ValueError("Duplikat candle.")
        book[bar.time] = bar
    return book


def audit(book, days, hour, cached_days=None):
    rows = []
    totals = Counter()
    for day in days:
        start = datetime.combine(day, time(hour))
        counts = {}
        for label, indices in (("warmup", range(-WARMUP, 0)), ("session", range(BARS))):
            slots = [book.get(start+i*STEP) for i in indices]
            counts[label+"_missing"] = sum(b is None for b in slots)
            counts[label+"_zero_volume"] = sum(b is not None and b.volume <= 0 for b in slots)
        reasons = [k for k, n in counts.items() if n]
        totals.update(reasons)
        totals.update({k+"_slots": n for k, n in counts.items()})
        rows.append(dict(day=str(day), valid=not reasons, reasons=reasons, **counts))
    valid = [r["day"] for r in rows if r["valid"]]
    return dict(hour=hour, candidates=len(rows), eligible=len(valid), valid=valid,
                excluded=[r for r in rows if not r["valid"]], counts=dict(totals),
                uncached_exchange_days=sorted(map(str, cached_days or [])))
