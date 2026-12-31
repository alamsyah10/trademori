"""Compare the registered default strategies on one common historical sample."""
from dataclasses import replace
from datetime import datetime, time

from . import backtest, market
from .model import BARS, D, STEP, ZERO
from .strategy import REGISTRY, select


def default_strategies():
    return tuple(select({"strategy": name}) for name in REGISTRY)


def metrics(result):
    """Summaries of closed trades only, using net P&L after modeled costs."""
    trades = result["trades"]
    count = len(trades)
    wins = result["wins"]
    gross_profit = sum((t["net"] for t in trades if t["net"] > 0), ZERO)
    gross_loss = -sum((t["net"] for t in trades if t["net"] < 0), ZERO)
    losses = sum(t["net"] < 0 for t in trades)
    net = result["balance"] - result["start"]
    no_signal = sum(p["reason"] == "Tanpa sinyal" for p in result["curve"])
    return dict(trades=count, wins=wins, losses=losses, flat=count-wins-losses,
                net_pnl=net, return_pct=net / result["start"] * 100,
                drawdown=result["drawdown"], fees=result["fees"],
                win_rate=D(wins) * 100 / count if count else None,
                profit_factor=gross_profit / gross_loss if gross_loss else None,
                expectancy=net / count if count else None,
                no_signal=no_signal,
                rejected=len(result["curve"])-result["skipped"]-no_signal-count)


def compare(bars, hour, cfg, days=None):
    """Apply identical data eligibility, initial capital, fee and slippage to all rules.

    Both chronological halves restart at the initial capital. They are descriptive
    robustness checks, not held-out validation or parameter optimization.
    """
    rules = default_strategies()
    warmup = max(rule.warmup for rule in rules)
    book = {}
    for bar in bars:
        if bar.time in book:
            raise ValueError("Ada waktu candle yang sama dua kali.")
        book[bar.time] = bar
    dates = sorted(set(days if days is not None else (t.date() for t in book)))
    eligible, excluded = [], []
    for day in dates:
        start = datetime.combine(day, time(hour))
        if market.closed_window(book, start, BARS) is None:
            excluded.append(dict(day=str(day), reason="session"))
        elif market.closed_window(book, start - warmup * STEP, warmup) is None:
            excluded.append(dict(day=str(day), reason="warmup"))
        else:
            eligible.append(day)
    if not eligible:
        raise ValueError(f"Tidak ada sesi yang dapat dibandingkan. Perlu {BARS} candle sesi "
                         f"dan {warmup} candle pemanasan berurutan dengan volume positif.")
    # Split the chronological candidate sample, before discarding incomplete dates.
    # Missing data must not move the boundary between halves.
    midpoint = len(dates) // 2
    early_set = set(dates[:midpoint])
    early = [day for day in eligible if day in early_set]
    late = [day for day in eligible if day not in early_set]

    def period(rule, sample, settings=cfg):
        if not sample:
            return None
        result = backtest.simulate(book.values(), hour, settings, sample, strategy=rule)
        return result

    def half(rule, sample):
        result = period(rule, sample)
        return metrics(result) if result else None

    rows = []
    for rule in rules:
        full = period(rule, eligible)
        stress = period(rule, eligible, replace(cfg, slip=cfg.slip * 2))
        rows.append(dict(**rule.describe(), **metrics(full),
                         stress_net=stress["balance"] - cfg.capital,
                         early=half(rule, early), late=half(rule, late)))
    return dict(start=str(dates[0]), end=str(dates[-1]), hour=hour,
                capital=cfg.capital, fee_pct=cfg.fee*100, slip_pct=cfg.slip*100,
                warmup=warmup, candidates=len(dates), eligible=len(eligible),
                eligible_dates=[str(day) for day in eligible], excluded=excluded,
                early_days=len(early), late_days=len(late),
                early_end=str(dates[midpoint-1]) if midpoint else None,
                rows=rows)
