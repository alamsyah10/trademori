"""Indicators use completed JST buckets only."""
from .model import Bar, D, STEP, ZERO
from .indicators import ema


def aggregate(bars, minutes):
    if minutes not in (15, 30, 60):
        raise ValueError("Interval tidak didukung")
    n = minutes//5
    result = []
    for i,b in enumerate(bars):
        if i and b.time != bars[i-1].time+STEP:
            raise ValueError("Candle terputus")
        if b.time.minute % minutes or i+n > len(bars):
            continue
        group = bars[i:i+n]
        result.append(Bar(b.time,b.open,max(x.high for x in group),
                          min(x.low for x in group),group[-1].close,sum(x.volume for x in group)))
    return result


def direction(bars, n=14):
    # Wilder smoothing, seeded with the earliest n true ranges.
    tr = up = down = ZERO
    dx = []
    adx = ZERO
    for i,(a,b) in enumerate(zip(bars,bars[1:]),1):
        plus, minus = b.high-a.high, a.low-b.low
        if i > n:
            tr -= tr/n
            up -= up/n
            down -= down/n
        tr += max(b.high,a.close)-min(b.low,a.close)
        up += plus if plus > max(minus,ZERO) else ZERO
        down += minus if minus > max(plus,ZERO) else ZERO
        if i >= n:
            dx.append(100*abs(up-down)/(up+down) if up+down else ZERO)
            if len(dx) == n:
                adx = sum(dx)/n
            elif len(dx) > n:
                adx = (adx*(n-1)+dx[-1])/n
    if len(dx) < n:
        raise ValueError("ADX belum siap")
    return tr/n, adx


def context(bars):
    if len(bars) < 60 or any(b.volume <= 0 for b in bars):
        raise ValueError("Butuh 60 candle lengkap")
    hourly = aggregate(bars,60)
    quarter = [b.close for b in aggregate(bars,15)]
    half = aggregate(bars,30)
    price = bars[-1].close
    atr, adx = direction(bars)
    trend = hourly[-1].close/hourly[-4].open-1
    fast, slow = ema(quarter,4), ema(quarter,10)
    volume = bars[-1].volume*12/sum(b.volume for b in bars[-13:-1])
    state = 'wait'
    if D('.0002') <= atr/price <= D('.012'):
        if trend > 0 and fast > slow and half[-1].close >= half[-2].close and adx >= 23:
            state = 'up'
        elif abs(trend) < D('.005') and adx < 20:
            state = 'range'
    return dict(state=state, atr=atr, adx=adx, relative_volume=volume, trend=trend)
