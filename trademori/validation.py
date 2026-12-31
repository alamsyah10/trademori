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


def day_trade(bars, cfg, mode):
    from .adaptive import signal, dynamic, trail
    from .execution import buy, sell, exit_price
    # Reserve at least 30 minutes after the last possible signal.
    for i in range(61,len(bars)-5):
        ctx = signal(bars[i-60:i],mode)
        if ctx['choice'] == 'cash':
            continue
        opening = bars[i]
        plan = dynamic(cfg,ctx,bars[i-1].close)
        pos, reason = buy(opening.time, opening.open, cfg.capital, plan)
        if not pos:
            return dict(day=str(opening.time.date()), rejected=reason)
        for j in range(i,len(bars)):
            b = bars[j]
            fill = exit_price(pos,b,j == len(bars)-1)
            if fill:
                raw, reason = fill
                t = sell(pos,raw,reason,b.time,plan)
                t.update(attribution(t,opening.open,raw,plan))
                t.update(signal=ctx,stop_fraction=plan.stop,entry_time=str(opening.time),exit_time=str(b.time))
                return t
            pos = trail(pos,b.close,plan)
    return None


def benchmark(book, days, hours, cfg, duration=2, mode='adaptive'):
    from .model import ZERO
    if duration not in (2,4,8) or not hours or max(hours)+duration > 30:
        raise ValueError("Sesi harus selesai paling lambat 06 JST berikutnya")
    count = duration*12
    valid, flags = shared(book,days,hours,count)
    if not valid:
        raise ValueError("Tidak ada tanggal bersama. Coba kurangi jam atau durasi.")
    rows = []
    for h in hours:
        fills, rejected = [], []
        for day in valid:
            start = datetime.combine(day,time(h))
            result = day_trade(closed_window(book,start-60*STEP,60+count),cfg,mode)
            if result:
                (rejected if 'rejected' in result else fills).append(result)
        totals = {k:sum((t[k] for t in fills),ZERO) for k in
                  ('net','zero_cost','fees','slip_cost','spread_cost','tick_cost')}
        rows.append(dict(hour=h, trades=len(fills), wins=sum(t['net']>0 for t in fills),
                         fills=fills, rejected=rejected, **totals))
    return dict(days=valid, excluded=flags, rows=rows, mode=mode, duration=duration)
