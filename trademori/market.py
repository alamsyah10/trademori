"""Read-only BTC spot data. Only a fixed GMO Coin public host is contacted."""
import csv
from datetime import date, datetime, timedelta
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import random
from threading import Lock
from time import monotonic
from .feed import public, FeedError, deadline
from .model import Bar, JST, STEP, BARS, number


def now():
    return datetime.now(JST).replace(tzinfo=None)


def day_bars(day):
    try:
        return _bars(day)
    except FeedError:
        raise
    except (TypeError, KeyError, AttributeError, OSError, ValueError, OverflowError) as exc:
        raise FeedError(f"GMO Coin · klines {day} · candle kosong atau format tidak valid.") from exc


def _bars(day):
    records = public("klines?symbol=BTC&interval=5min&date=" + day.strftime("%Y%m%d"))
    if not isinstance(records, list) or not records:
        raise ValueError(f"Data GMO Coin kosong untuk {day}.")
    result = []
    for item in records:
        t = datetime.fromtimestamp(int(item["openTime"]) / 1000, JST)
        result.append(Bar.parse(t, [item[k] for k in ("open", "high", "low", "close", "volume")]))
    return result


def exchange_day(at):
    return (at - timedelta(hours=6)).date()


_cache_lock = Lock()
_recent = None


@lru_cache(maxsize=180)
def _archive(day):
    return tuple(day_bars(day))


def archive(day):
    return cached_day(day)


def cached_day(day):
    """Coalesce concurrent reads; cache finalized days and briefly share live candles."""
    global _recent
    limit = deadline.get()
    if not _cache_lock.acquire(timeout=30 if limit is None else max(0, limit-monotonic())):
        raise FeedError("Klines · waktu antrean cache habis.")
    try:
        # Allow a minute at the 06:00 JST exchange-day rollover for final publication.
        if day < exchange_day(now() - timedelta(minutes=1)):
            return _archive(day)
        if _recent and _recent[0] == day and monotonic() - _recent[1] < 2:
            return _recent[2]
        bars = tuple(day_bars(day))
        _recent = (day, monotonic(), bars)
        return bars
    finally:
        _cache_lock.release()


def closed_window(book, start, count):
    """Require consecutive, positive-volume bars at exact five-minute timestamps."""
    bars = [book.get(start + i * STEP) for i in range(count)]
    if any(b is None or b.volume <= 0 for b in bars):
        return None
    return bars


def history(n, end, *, hour=20, warmup=0):
    if n not in (7, 30, 90) or end >= now().date() or end - timedelta(days=n-1) < date(2021,4,15):
        raise ValueError("Pilih rentang yang berakhir paling lambat kemarin, mulai 15 April 2021.")
    dates = [end - timedelta(days=i) for i in reversed(range(n))]
    first = datetime.combine(dates[0], datetime.min.time()).replace(hour=hour)
    earliest = exchange_day(first - warmup * STEP)
    if earliest < date(2021, 4, 15):
        raise ValueError("Data pemanasan berada sebelum 15 April 2021.")
    fetch_dates = [earliest, *dates] if earliest < dates[0] else dates
    # The preceding JST calendar day is still updating until 06:00.
    today = now()
    def get_day(d):
        if d == today.date()-timedelta(days=1) and today.hour < 6:
            return cached_day(d)
        return archive(d)
    with ThreadPoolExecutor(3) as pool:
        bars = [b for batch in pool.map(get_day, fetch_dates) for b in batch]
    return bars, dates


def status():
    data = public("status")
    if not isinstance(data, dict) or data.get("status") not in ("OPEN","PREOPEN","MAINTENANCE"):
        raise FeedError("GMO Coin · status · format status pasar tidak dikenal.")
    if data["status"] != "OPEN":
        raise FeedError(f"GMO Coin · status · {data['status']}. Tunggu pasar dibuka.")
    return "OPEN"


def quotes():
    status()
    return ticker()


def ticker(*, require_fresh=True):
    rows = public("ticker?symbol=BTC")
    try:
        item = rows[0]
        stamp = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError
        t = stamp.astimezone(JST).replace(tzinfo=None)
        ask, bid = number(item["ask"]), number(item["bid"])
        if item["symbol"] != "BTC" or not 0 < bid <= ask:
            raise ValueError
    except (TypeError, KeyError, ValueError, IndexError, AttributeError, OverflowError) as exc:
        raise FeedError("GMO Coin · ticker · harga BTC kosong atau format tidak valid.") from exc
    age = (now()-t).total_seconds()
    if age < -3 or (require_fresh and age > 45):
        raise FeedError("GMO Coin · ticker · data kedaluwarsa atau jam laptop berbeda. Sinkronkan waktu Windows.")
    return ask, bid, t


def diagnose():
    day = (now() - timedelta(hours=6)).date() - timedelta(days=1)
    def run(probe):
        label, func = probe
        start = monotonic()
        try:
            result = func()
            return {"ok": True, "message": f"{label} · OK · {result} ({monotonic()-start:.1f} dtk)"}
        except FeedError as exc:
            return {"ok": False, "message": str(exc)}
        except Exception:
            return {"ok": False, "message": label+" · format data tidak dikenali."}
    def ticker_probe():
        # REST ticker timestamp is the last execution, not the response time.
        stamp = ticker(require_fresh=False)[2]
        return ("BTC/JPY · transaksi terakhir " + stamp.strftime("%d/%m %H:%M:%S JST")
                + f" ({max(0, (now()-stamp).total_seconds()):.0f} dtk lalu; bukan usia koneksi)")
    probes = [("status", status), ("ticker", ticker_probe),
              ("klines",lambda: f"{len(day_bars(day))} candle untuk {day}")]
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(run, probes))


def from_csv(data):
    reader = csv.DictReader(StringIO(data.lstrip("\ufeff")))
    if reader.fieldnames != ["time", "open", "high", "low", "close", "volume"]:
        raise ValueError("Header CSV harus time,open,high,low,close,volume")
    bars = []
    for row in reader:
        try:
            t = datetime.fromisoformat(row["time"].replace("Z", "+00:00"))
            b = Bar.parse(t, [row[k] for k in reader.fieldnames[1:]])
            if b.time + STEP > now() or None in row:
                raise ValueError
            bars.append(b)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f"Periksa waktu dan OHLCV baris {reader.line_num}.") from exc
    return bars


def _demo_prefix(start, price, count):
    # Build backwards from the session open, independently of the session RNG.
    rng = random.Random(start.toordinal())
    prefix = []
    for i in range(1, count + 1):
        previous = round(price * (1 + rng.gauss(0, .0023)))
        prefix.append(Bar.parse(start - STEP*i, (previous, max(previous, price),
                                min(previous, price), price, rng.randint(1, 30))))
        price = previous
    return reversed(prefix)


def demo(hour, warmup=0):
    """Seeded random walk, deliberately independent of any exchange prices."""
    rng = random.Random(1337)
    bars = []
    price = 11_000_000
    for i in range(30):
        start = datetime(2025, 1, 1, hour) + timedelta(days=i)
        if warmup:
            bars.extend(_demo_prefix(start, price, warmup))
        for j in range(BARS):
            close = round(price * (1 + rng.gauss(0, .0023)))
            high = round(max(close, price) * (1 + rng.random() * .0015))
            low = round(min(close, price) * (1 - rng.random() * .0015))
            bars.append(Bar.parse(start + j * STEP, (price, high, low, close, rng.randint(1, 30))))
            price = close
    return bars
