"""A single public BTC/JPY ticker subscription per active paper worker."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import json
import random
from threading import Event, Lock, Thread
from time import monotonic

from websockets.sync.client import connect

from .feed import FeedError
from .model import JST, number

URL = "wss://api.coin.z.com/ws/public/v1"
SUBSCRIBE = {"command": "subscribe", "channel": "ticker", "symbol": "BTC"}
MAX_AGE = 15


def _now():
    return datetime.now(JST).replace(tzinfo=None)


@dataclass(frozen=True)
class Quote:
    ask: Decimal
    bid: Decimal
    stamp: datetime
    generation: int
    received: float


class TickerFeed:
    """Thread-owned connection; callers only read immutable in-memory snapshots."""
    def __init__(self, connector=connect, *, clock=_now, timer=monotonic):
        self._connect = connector
        self._now = clock
        self._timer = timer
        self._lock = Lock()
        self._stop = Event()
        self._thread = Thread(target=self._run, name="gmo-ticker", daemon=True)
        self._quote = None
        self._generation = 0
        self._state = "connecting"
        self._message = "Menunggu ticker BTC/JPY."
        self._reconnects = 0

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread.ident is not None:
            self._thread.join(timeout=8)
        self._invalidate("idle", "Feed dihentikan.")

    def _invalidate(self, state, message):
        with self._lock:
            self._quote = None
            self._generation += 1
            self._state, self._message = state, message

    def _fresh(self, q, elapsed, now):
        return q is not None and 0 <= elapsed-q.received <= MAX_AGE and -3 <= (now-q.stamp).total_seconds() <= MAX_AGE

    def quote(self):
        with self._lock:
            if self._fresh(self._quote, self._timer(), self._now()):
                return self._quote
            raise FeedError("GMO Coin · WebSocket · " +
                            ("ticker kedaluwarsa." if self._quote else self._message))

    def snapshot(self):
        with self._lock:
            q = self._quote
            age = None if q is None else round(max(0, self._timer()-q.received), 1)
            state = self._state
            message = self._message
            if state == "live" and not self._fresh(q, self._timer(), self._now()):
                state, message = "stale", "Ticker kedaluwarsa."
            return dict(source="websocket", state=state, age=age,
                        reconnects=self._reconnects, message=message)

    def _accept(self, raw):
        try:
            item = json.loads(raw)
            if not isinstance(item, dict):
                raise ValueError
            if item.get("error") or item.get("message_code"):
                raise FeedError("GMO Coin · WebSocket · langganan ditolak.")
            if item.get("channel") != "ticker":
                return
            if item.get("symbol") != "BTC":
                return
            stamp = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError
            stamp = stamp.astimezone(JST).replace(tzinfo=None)
            ask, bid = number(item["ask"]), number(item["bid"])
            if not 0 < bid <= ask:
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            if isinstance(exc, FeedError):
                raise
            raise FeedError("GMO Coin · WebSocket · format ticker tidak valid.") from exc
        at, received = self._now(), self._timer()
        if not -3 <= (at-stamp).total_seconds() <= MAX_AGE:
            raise FeedError("GMO Coin · WebSocket · waktu ticker tidak valid atau kedaluwarsa.")
        with self._lock:
            if self._stop.is_set():
                return
            previous = self._quote
            # Duplicate or out-of-order timestamps cannot refresh freshness.
            if previous and stamp <= previous.stamp:
                return
            if previous and (not self._fresh(previous, received, at)
                             or (stamp-previous.stamp).total_seconds() > MAX_AGE):
                self._generation += 1
            self._quote = Quote(ask, bid, stamp, self._generation, received)
            self._state, self._message = "live", "Ticker BTC/JPY aktif."

    def _run(self):
        delay = 2
        try:
            while not self._stop.is_set():
                started = self._timer()
                try:
                    with self._connect(URL, open_timeout=5, close_timeout=1,
                                       ping_interval=20, ping_timeout=10,
                                       max_size=65536, max_queue=16) as ws:
                        try:
                            ws.send(json.dumps(SUBSCRIBE))
                            first = self._timer()
                            while not self._stop.is_set():
                                try:
                                    raw = ws.recv(timeout=1)
                                except TimeoutError:
                                    raw = None
                                if raw is not None:
                                    self._accept(raw)
                                try:
                                    self.quote()
                                except FeedError:
                                    if self._timer()-first >= MAX_AGE:
                                        raise FeedError("GMO Coin · WebSocket · tidak ada ticker baru.")
                        except Exception:
                            self._invalidate("reconnecting", "Koneksi WebSocket terputus.")
                            raise
                    if self._stop.is_set():
                        break
                except Exception as exc:
                    message = str(exc) if isinstance(exc, FeedError) else "Koneksi WebSocket terputus."
                    # Invalidate before waiting or reconnecting; never reuse pre-gap prices.
                    self._invalidate("reconnecting", message)
                    with self._lock:
                        self._reconnects += 1
                    if self._timer()-started >= 60:
                        delay = 2
                    if self._stop.wait(delay + random.uniform(0, 1)):
                        break
                    delay = min(60, delay*2)
        finally:
            self._invalidate("idle", "Feed dihentikan.")
