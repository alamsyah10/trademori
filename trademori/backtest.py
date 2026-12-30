"""Walk forward through complete two-hour sessions, one attempt per day."""
from datetime import datetime, time
from .model import STEP, BARS, ZERO, Settings
from .market import closed_window
from .strategy import LAST_SIGNAL, Strategy
from .execution import buy, exit_price, sell


def run_day(bars, balance, cfg, strategy, prior):
    for i in range(1, LAST_SIGNAL + 1):
        if not strategy.triggered(prior, bars[:i]):
            continue
        # The next open is the earliest permitted entry.
        pos, skip = buy(bars[i].time, bars[i].open, balance, cfg)
        if not pos:
            return None, skip
        for j in range(i, BARS):
            fill = exit_price(pos, bars[j], j == BARS - 1)
            if fill:
                price, reason = fill
                return sell(pos, price, reason, bars[j].time, cfg), reason
    return None, "Tanpa sinyal"


def simulate(bars, hour: int, cfg: Settings, days=None, *, strategy=Strategy()):
    book = {}
    for b in bars:
        if b.time in book:
            raise ValueError("Ada waktu candle yang sama dua kali.")
        book[b.time] = b
    dates = days if days is not None else sorted({t.date() for t in book})
    balance = peak = cfg.capital
    trades, curve = [], []
    worst = ZERO
    skipped = missing_warmup = 0
    for day in dates:
        start = datetime.combine(day, time(hour))
        prior = closed_window(book, start - strategy.warmup * STEP, strategy.warmup)
        block = closed_window(book, start, BARS)
        trade = None
        if block is None:
            skipped += 1
            reason = "Data tidak lengkap"
        elif prior is None:
            skipped += 1
            missing_warmup += 1
            reason = "Pemanasan tidak lengkap"
        else:
            trade, reason = run_day(block, balance, cfg, strategy, prior)
        if trade:
            trades.append(trade)
            balance += trade["net"]
        peak = max(peak, balance)
        worst = max(worst, (peak - balance) / peak * 100)
        curve.append(dict(day=str(day), balance=balance, reason=reason))
    if not curve or skipped == len(curve):
        if missing_warmup:
            raise ValueError(f"Perlu {strategy.warmup} candle 5 menit berurutan dengan volume positif "
                             "tepat sebelum sesi untuk pemanasan.")
        raise ValueError("Tidak ada sesi lengkap. Periksa jam JST dan data 24 candle per sesi.")
    return dict(balance=balance, start=cfg.capital, drawdown=worst, trades=trades,
                wins=sum(t["net"] > 0 for t in trades), skipped=skipped,
                missing_warmup=missing_warmup, fees=sum((t["fees"] for t in trades), ZERO), curve=curve)
