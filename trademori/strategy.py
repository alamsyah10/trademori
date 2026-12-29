"""One long-only session breakout hypothesis. No orders or I/O here."""
from .model import Bar, D


def breakout(closed: list[Bar]) -> bool:
    # Decision after a completed candle. No entry in the final 30 minutes.
    if not 4 <= len(closed) <= 18:
        return False
    level = max(b.high for b in closed[:3])
    last = closed[-1]
    previous_volume = sum(b.volume for b in closed[-4:-1])
    return (closed[-2].close <= level < last.close
            and last.volume * D(3) > previous_volume > 0)
