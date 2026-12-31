"""Fixed experimental long-only rules; no fitting on evaluation dates."""
from .regime import context
from .indicators import ema
from .model import D

NAMES = ('pullback','vwap','breakout','adaptive')


def signal(bars, mode='adaptive'):
    if mode not in NAMES:
        raise ValueError("Unknown mode")
    ctx = context(bars[-60:])
    x, y = bars[-2:]
    prior = bars[-13:-1]
    avg = ema([b.close for b in prior],9)
    vwap = sum((b.high+b.low+b.close)*b.volume for b in prior)/(3*sum(b.volume for b in prior))
    choice = 'cash'
    if ctx['state'] == 'up':
        if mode != 'pullback' and y.close > max(b.high for b in prior) and ctx['relative_volume'] >= D('1.5'):
            choice = 'breakout'
        elif x.low <= avg < y.close and y.close > x.close and ctx['relative_volume'] >= 1:
            choice = 'pullback'
    elif ctx['state'] == 'range' and x.close < vwap-ctx['atr'] <= y.close < vwap:
        choice = 'vwap'
    if mode not in ('adaptive',choice):
        choice = 'cash'
    return dict(ctx, choice=choice, vwap=vwap)
