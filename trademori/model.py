"""Prices and balances are JPY. All internal times are naive JST bar starts."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, InvalidOperation

JST = timezone(timedelta(hours=9))
STEP = timedelta(minutes=5)
BARS = 24
ZERO = D(0)
ONE = D(1)


def number(value, low="0", high="1e12"):
    try:
        x = D(str(value))
        if x.is_finite() and D(low) <= x <= D(high) and x.as_tuple().exponent >= -12:
            return x
    except (InvalidOperation, ValueError):
        pass
    raise ValueError(f"Angka harus antara {low} dan {high}, maksimal 12 desimal.")


@dataclass(frozen=True)
class Bar:
    time: datetime
    open: D
    high: D
    low: D
    close: D
    volume: D

    @classmethod
    def parse(cls, time, values):
        if time.tzinfo is not None:
            time = time.astimezone(JST).replace(tzinfo=None)
        if time.minute % 5 or time.second or time.microsecond:
            raise ValueError("Gunakan waktu awal candle 5 menit.")
        o, h, l, c, v = map(number, values)
        if not (0 < l <= min(o, c) <= max(o, c) <= h):
            raise ValueError("Harga OHLC tidak valid.")
        return cls(time, o, h, l, c, v)


@dataclass(frozen=True)
class Settings:
    capital: D = D("5000")
    step: D = D("0.00001")
    fee: D = D("0.0005")
    slip: D = D("0.0005")
    risk: D = D("0.005")
    stop: D = D("0.008")
    target: D = D("0.016")

    @classmethod
    def form(cls, data):
        return cls(capital=number(data["capital"], "1", "5000"),
                   fee=number(data["fee"], "0", "5") / 100,
                   slip=number(data["slip"], "0", "5") / 100)
