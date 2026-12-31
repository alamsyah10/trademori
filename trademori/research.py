"""Offline research and resumable downloads. Each fold has independent capital."""
import argparse
from dataclasses import replace, asdict
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
import random
import sqlite3
from contextlib import closing

from . import backtest, market
from .comparison import metrics, default_strategies
from .model import Bar, Settings, STEP, BARS, ZERO, D
from .strategy import WARMUP
from .coverage import audit, index_bars
from . import costs, search

DATA = Path(__file__).resolve().parents[1] / "data"
DAY = timedelta(days=1)


def init(db):
    db.execute("CREATE TABLE IF NOT EXISTS candles(day TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS experiments(id INTEGER PRIMARY KEY, at TEXT, report TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS market_rules(id INTEGER PRIMARY KEY, at TEXT NOT NULL, payload TEXT NOT NULL)")


def download(db, first, last):
    if not date(2021, 4, 15) <= first <= last < market.exchange_day(market.now()-timedelta(minutes=1)):
        raise ValueError("Hanya hari bursa yang sudah selesai, sejak 2021-04-15.")
    while first <= last:
        if not db.execute("SELECT 1 FROM candles WHERE day=?", (str(first),)).fetchone():
            bars = market.archive(first)
            if (not bars or any(market.exchange_day(b.time) != first for b in bars)
                    or len({b.time for b in bars}) != len(bars)):
                raise ValueError(f"Invalid exchange day {first}")
            rows = [[str(b.time), *map(str, (b.open, b.high, b.low, b.close, b.volume))] for b in bars]
            with db:
                db.execute("INSERT INTO candles VALUES (?,?)", (str(first), json.dumps(rows)))
        first += DAY


def bootstrap(trades, capital, seed=42):
    """Resample realized net JPY; fixed trade sizes, no intraday path."""
    if len(trades) < 2:
        return None
    rng = random.Random(seed)
    pnl = [t["net"] for t in trades]
    paths = [sum(rng.choices(pnl, k=len(pnl)), ZERO) for _ in range(1000)]
    paths.sort()
    return dict(seed=seed, paths=1000, pnl_p05=paths[49], pnl_p50=paths[499],
                pnl_p95=paths[949], negative_paths=sum(n < 0 for n in paths))


def evaluate(bars, days, hour, cfg, train=60, test=30, *, optimize=False, minimum=1, reserve=0):
    if not 6 <= hour <= 22 or min(train, test) < 1 or len(days) < train+test:
        raise ValueError("Jam 06–22 JST dan rentang minimal train + test diperlukan.")
    if reserve < 0 or minimum < 1 or len(days)-reserve < train+test:
        raise ValueError("Sampel pelatihan, uji atau cadangan tidak valid.")
    if any(y-x != DAY for x, y in zip(days, days[1:])):
        raise ValueError("Tanggal harus berurutan.")
    book = index_bars(bars)
    coverage = audit(book, days, hour)
    eligible, regimes = [], {}
    for d in days:
        start = datetime.combine(d, time(hour))
        window = market.closed_window(book, start-WARMUP*STEP, WARMUP+BARS)
        if window:
            eligible.append(d)
            # Only pre-session prices determine regime.
            change = window[WARMUP-1].close / window[0].open - 1
            regimes[str(d)] = "up" if change > D(".005") else "down" if change < D("-.005") else "flat"

    def run(rule, sample, settings=cfg):
        subset = [book[datetime.combine(d, time(hour))+i*STEP]
                  for d in sample for i in range(-rule.warmup, BARS)]
        return backtest.simulate(subset, hour, settings, sample, strategy=rule)

    folds = []
    boundary = len(days)-reserve
    for cut in range(train, boundary-test+1, test):
        fit = [d for d in days[cut-train:cut] if d in eligible]
        hold = [d for d in days[cut:cut+test] if d in eligible]
        fold = dict(train_start=days[cut-train], train_end=days[cut-1], test_start=days[cut],
                    test_end=days[cut+test-1], train_days=len(fit), test_days=len(hold))
        folds.append(fold)
        if not fit or not hold:
            fold["skipped"] = True
            continue
        candidates = []
        fold["grid"] = {}
        for family in default_strategies():
            best, trials = search.fit(family, cfg, lambda r,c: metrics(run(r, fit, c)), optimize, minimum)
            candidates.append(best)
            fold["grid"][family.name] = trials
        qualified = [row for row in candidates if row[2]["trades"] >= minimum and row[2]["net_pnl"] > 0]
        fold["training"] = {r.name: m for r, _, m in candidates}
        fold["selected"] = max(qualified, key=lambda row: row[2]["net_pnl"])[0].name if qualified else "cash"
        fold["holdout"] = {}
        for rule, settings, stats in candidates:
            result = run(rule, hold, settings)
            trades = result["trades"]
            fold["holdout"][rule.name] = dict(**metrics(result),
                configuration=search.describe(rule, settings), qualified=stats["trades"] >= minimum,
                gross_profit=sum((t["net"] for t in trades if t["net"]>0), ZERO),
                gross_loss=-sum((t["net"] for t in trades if t["net"]<0), ZERO),
                stress_net=run(rule, hold, replace(settings, slip=settings.slip*2))["balance"]-cfg.capital,
                bootstrap=bootstrap(trades, cfg.capital),
                regime_net={k: sum((t["net"] for t in trades if regimes[t["day"]] == k), ZERO)
                            for k in ("up", "down", "flat")})
        fold["selected_net"] = ZERO if fold["selected"] == "cash" else fold["holdout"][fold["selected"]]["net_pnl"]
    if not any("holdout" in f for f in folds):
        raise ValueError("Tidak ada fold lengkap dengan data valid.")
    return dict(hour=hour, valid=eligible, coverage=coverage, folds=folds, reserved=days[boundary:], unused_tail=(boundary-train)%test)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["bench", "fetch", "run", "audit", "list", "show", "rules-fetch", "rules-list"])
    p.add_argument("--end", type=date.fromisoformat, default=market.exchange_day(market.now()-timedelta(minutes=1))-DAY)
    p.add_argument("--days", type=int, default=365)
    p.add_argument("--hours", type=int, nargs="+", default=[20])
    p.add_argument("--train", type=int, default=60)
    p.add_argument("--test", type=int, default=30)
    p.add_argument("--id", type=int)
    p.add_argument("--fee", default="0.05")
    p.add_argument("--slip", default="0.05")
    p.add_argument("--capital", default="5000")
    p.add_argument("--spread", default="0")
    p.add_argument("--fee-rounding", choices=["ceil", "exact"], default="ceil")
    p.add_argument("--rules-id", type=int)
    p.add_argument("--optimize", action="store_true")
    p.add_argument("--min-trades", type=int, default=1)
    p.add_argument("--reserve", type=int, default=0)
    p.add_argument("--duration", type=int, choices=[2,4,8], default=2)
    p.add_argument("--mode", choices=["adaptive","vwap","pullback","breakout"], default="adaptive")
    a = p.parse_args()
    DATA.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DATA/"research.db")) as db:
        init(db)
        if a.action == "rules-fetch":
            print(json.dumps(costs.snapshot(db, market.now()), default=str))
            return
        if a.action == "rules-list":
            print(json.dumps([costs.load_rules(db, i) for i, in db.execute(
                "SELECT id FROM market_rules ORDER BY id DESC")], default=str))
            return
        if a.action == "list":
            print(json.dumps(db.execute("SELECT id,at FROM experiments ORDER BY id DESC").fetchall()))
            return
        if a.action == "show":
            row = db.execute("SELECT report FROM experiments WHERE id=?", (a.id,)).fetchone()
            if not row:
                p.error("Unknown experiment id")
            print(row[0])
            return
        if not 1 <= a.days <= 1800 or any(not 6 <= h <= 22 for h in a.hours):
            p.error("Use 1–1800 days and hours 6–22")
        days = [a.end-i*DAY for i in reversed(range(a.days))]
        first = days[0] - (DAY if min(a.hours) < 11 else timedelta())
        if a.action == "fetch":
            download(db, first, a.end)
            print("Cache ready", first, a.end)
            return
        rules = costs.load_rules(db, a.rules_id) if a.rules_id is not None else None
        cfg = costs.configure(vars(a), rules)
        rows = db.execute("SELECT day,payload FROM candles WHERE day BETWEEN ? AND ? ORDER BY day",
                          (str(first), str(a.end))).fetchall()
        absent = {first+i*DAY for i in range((a.end-first).days+1)} - {date.fromisoformat(d) for d, _ in rows}
        bars = []
        for d, payload in rows:
            parsed = [Bar.parse(datetime.fromisoformat(t), v) for t, *v in json.loads(payload)]
            if not parsed or any(str(market.exchange_day(b.time)) != d for b in parsed):
                p.error("Cache contains invalid exchange day "+d)
            bars.extend(parsed)
        if a.action == "audit":
            book = index_bars(bars)
            print(json.dumps(dict(results=[audit(book, days, h, absent) for h in a.hours])))
            return
        if absent:
            p.error("Cache incomplete. Run fetch with the same range and hours.")
        if a.action == "bench":
            from .validation import benchmark
            if not 0 <= a.reserve < len(days) or len(set(a.hours)) != len(a.hours):
                p.error("Invalid reserve or duplicate hours")
            result = benchmark(index_bars(bars), days[:len(days)-a.reserve], a.hours, cfg, a.duration, a.mode)
            result.update(settings=vars(a), execution=asdict(cfg), rules=rules,
                          version="0.9.9", data_sha256=sha256("".join(r[1] for r in rows).encode()).hexdigest())
            print(json.dumps(result,default=str))
            return
        report = dict(version="0.9.1", settings=vars(a), execution=asdict(cfg), market_rules=rules, data_sha256=sha256(
            "".join(r[1] for r in rows).encode()).hexdigest(),
            strategies=[s.describe() for s in default_strategies()],
            results=[evaluate(bars, days, h, cfg, a.train, a.test, optimize=a.optimize, minimum=a.min_trades, reserve=a.reserve) for h in a.hours])
        with db:
            cur = db.execute("INSERT INTO experiments(at,report) VALUES (?,?)",
                             (str(market.now()), json.dumps(report, default=str)))
        print(json.dumps({"id": cur.lastrowid, **report}, default=str))


if __name__ == "__main__":
    main()
