"""Fair, fixed-size attribution on completed bars. No order routing."""
from datetime import datetime, time
from .model import STEP
from .market import closed_window


def maintenance(t):
    # Scheduled Saturday outage + spot pre-open. This is a calendar flag only.
    return t.weekday() == 5 and time(9) <= t.time() < time(11, 10)


def shared(book, days, hours, count=24):
    valid, flags = [], {}
    for day in days:
        reasons = {}
        for h in hours:
            first = datetime.combine(day, time(h))-60*STEP
            planned = any(maintenance(first+i*STEP) for i in range(60+count))
            if planned or not closed_window(book, first, 60+count):
                reasons[h] = 'scheduled' if planned else 'gap'
        if reasons:
            flags[str(day)] = reasons
        else:
            valid.append(day)
    return valid, flags


def attribution(trade, entry, exit_price, cfg):
    q = trade['qty']
    gross = q*(exit_price-entry)
    spread = q*(entry+exit_price)*cfg.spread/2
    slip = q*(entry+exit_price)*cfg.slip
    tick = gross-spread-slip-trade['fees']-trade['net']
    return dict(zero_cost=gross, spread_cost=spread, slip_cost=slip, tick_cost=tick)
