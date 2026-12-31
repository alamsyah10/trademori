"""Read-only GMO Coin spot order book; transport and quote health are independent."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import json
import random
import re
import ssl
import socket
from threading import Event, Lock, Thread
from time import monotonic

from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from .feed import FeedError
from .model import JST, number

URL = "wss://api.coin.z.com/ws/public/v1"
SUBSCRIBE = {"command": "subscribe", "channel": "orderbooks", "symbol": "BTC"}
MAX_AGE = 15                  # executable quote freshness, not a socket timeout
MAX_SILENCE = 60              # no matching order book frames
MAX_FUTURE = 3
# One connection at a time per server, including a diagnostic and a departing worker.
_CONNECTION = Lock()
_next_subscription = 0.0


def _now():
    return datetime.now(JST).replace(tzinfo=None)


@dataclass(frozen=True)
class Quote:
    ask: Decimal
    bid: Decimal
    stamp: datetime
    generation: int
    received: float
    asks: tuple = ()
    bids: tuple = ()


class SubscriptionError(FeedError):
    """Exchange refused the public subscription; only a safe code is retained."""


def parse_book(item):
    """Read best executable prices from a full, two-sided snapshot."""
    stamp = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("missing timezone")
    stamp = stamp.astimezone(JST).replace(tzinfo=None)

    def prices(side):
        rows = item[side]
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty order book")
        result = []
        for level in rows:
            price, size = number(level["price"]), number(level["size"])
            if price <= 0 or size <= 0:
                raise ValueError("invalid order book level")
            result.append(price)
        return result

    ask, bid = min(prices("asks")), max(prices("bids"))
    if bid > ask:
        raise ValueError("crossed order book")
    return ask, bid, stamp


def connection_message(exc):
    """Never include arbitrary server text, proxy addresses or credentials."""
    if isinstance(exc, SubscriptionError):
        return str(exc)
    if isinstance(exc, InvalidStatus):
        return f"Handshake WebSocket ditolak (HTTP {exc.response.status_code})."
    if isinstance(exc, ssl.SSLError):
        return "TLS WebSocket gagal. Periksa sertifikat dan jam sistem."
    if isinstance(exc, socket.gaierror):
        return "DNS WebSocket gagal."
    if isinstance(exc, ConnectionClosed):
        code = exc.rcvd.code if exc.rcvd else 1006
        return f"Koneksi WebSocket ditutup (kode {code})."
    if isinstance(exc, TimeoutError):
        return "Waktu tunggu WebSocket habis."
    if isinstance(exc, FeedError):
        return str(exc)
    return "Koneksi WebSocket gagal atau terputus."


class OrderBookFeed:
    """Thread-owned socket, immutable sampled quotes, cumulative diagnostics."""

    def __init__(self, connector=connect, *, clock=_now, timer=monotonic):
        self._connect = connector
        self._now = clock
        self._timer = timer
        self._lock = Lock()
        self._stop = Event()
        self._thread = Thread(target=self._run, name="gmo-orderbook", daemon=True)
        self._transport = "connecting"
        self._quote = None
        self._valid = False
        self._generation = 0
        self._message = "Menunggu koneksi WebSocket."
        self._last_error = None
        self._last_frame = self._last_received = self._last_stamp = None
        self._connection_frame = None
        self._retry_at = None
        self._reconnects = self._failures = self._frames = self._accepted = 0
        self._duplicates = self._rejected = self._gaps = 0

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread.ident is not None:
            self._thread.join(timeout=8)
        with self._lock:
            self._valid = False
            self._transport, self._message = "idle", "Feed dihentikan."
            self._retry_at = None

    def _fresh(self, elapsed, now):
        q = self._quote
        return (self._valid and q is not None
                and 0 <= elapsed-q.received <= MAX_AGE
                and -MAX_FUTURE <= (now-q.stamp).total_seconds() <= MAX_AGE)

    def _health(self, elapsed, now):
        if self._transport != "connected":
            return "unavailable", self._message
        if self._fresh(elapsed, now):
            return "fresh", "Order book BTC/JPY aktif."
        if self._valid:
            return "stale", "Order book kedaluwarsa; menunggu snapshot baru."
        return ("invalid" if self._quote is not None or self._message != "Menunggu order book BTC/JPY."
                else "waiting"), self._message

    def quote(self):
        with self._lock:
            state, message = self._health(self._timer(), self._now())
            if state == "fresh":
                return self._quote
            raise FeedError("GMO Coin · WebSocket · " + message)

    def snapshot(self):
        with self._lock:
            elapsed, now = self._timer(), self._now()
            quality, message = self._health(elapsed, now)
            state = ("live" if quality == "fresh" else "stale") if self._transport == "connected" else self._transport

            def age(received):
                return None if received is None else round(max(0, elapsed-received), 1)

            return dict(source="websocket", channel="orderbooks", transport=self._transport,
                        state=state, quote_state=quality, age=age(self._last_received),
                        frame_age=age(self._last_frame),
                        snapshot_age=None if self._last_stamp is None else round((now-self._last_stamp).total_seconds(), 1),
                        reconnects=self._reconnects, failures=self._failures, frames=self._frames,
                        accepted=self._accepted, duplicates=self._duplicates, rejected=self._rejected,
                        gaps=self._gaps, generation=self._generation,
                        retry_in=None if self._retry_at is None else round(max(0, self._retry_at-elapsed), 1),
                        message=message, last_error=self._last_error)

    def _break_quote(self):
        # Caller holds the lock. A later valid snapshot may never hide this gap.
        if self._valid:
            self._generation += 1
            self._gaps += 1
        self._valid = False

    def _connected(self):
        with self._lock:
            if not self._stop.is_set():
                self._transport, self._message = "connected", "Menunggu order book BTC/JPY."
                self._connection_frame = None
                self._retry_at = None

    def _disconnect(self, message, retry_at=None):
        with self._lock:
            self._break_quote()
            self._quote = None
            self._transport, self._message = "reconnecting", message
            self._retry_at = retry_at
            self._last_error = message
            self._failures += 1

    def _reject(self, message):
        # A malformed current snapshot cannot support an execution.
        self._rejected += 1
        self._break_quote()
        self._message = self._last_error = message

    def _accept(self, raw):
        try:
            item = json.loads(raw)
            if not isinstance(item, dict):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            with self._lock:
                self._reject("Format pesan WebSocket tidak valid.")
            return
        if item.get("error") or item.get("message_code"):
            error = item.get("message_code") or item.get("error")
            code = re.search(r"\bERR-\d{1,8}\b", str(error))
            raise SubscriptionError("Langganan WebSocket ditolak" +
                                    (f" ({code.group(0)})." if code else "."))
        if item.get("channel") != SUBSCRIBE["channel"] or item.get("symbol") != SUBSCRIBE["symbol"]:
            return
        with self._lock:
            if self._stop.is_set():
                return
            at, received = self._now(), self._timer()
            self._transport = "connected"
            self._last_frame = self._connection_frame = received
            self._frames += 1
            try:
                ask, bid, stamp = parse_book(item)
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                self._reject("Order book kosong, crossed, atau format harga tidak valid.")
                return
            previous = self._quote
            if previous and stamp < previous.stamp:
                self._rejected += 1
                self._last_error = "Snapshot order book tidak berurutan."
                return
            if previous and stamp == previous.stamp:
                if (ask, bid) != (previous.ask, previous.bid):
                    self._reject("Harga berbeda pada timestamp order book yang sama.")
                else:
                    self._duplicates += 1
                # Repeated delivery proves transport activity, not a new snapshot.
                return
            if not -MAX_FUTURE <= (at-stamp).total_seconds() <= MAX_AGE:
                self._reject("Timestamp order book terlalu lama atau di masa depan. Periksa jam sistem.")
                return
            if previous and (not self._fresh(received, at)
                             or (stamp-previous.stamp).total_seconds() > MAX_AGE):
                self._break_quote()
            def depth(side):
                levels = [(Decimal(str(r["price"])), Decimal(str(r["size"]))) for r in item[side]]
                return tuple(sorted(levels, reverse=side == "bids")[:20])

            self._quote = Quote(ask, bid, stamp, self._generation, received, depth("asks"), depth("bids"))
            self._last_received, self._last_stamp = received, stamp
            self._valid = True
            self._accepted += 1
            self._message = "Order book BTC/JPY aktif."

    def _silent(self, since):
        with self._lock:
            last = self._connection_frame
            return self._timer() - (since if last is None else last) >= MAX_SILENCE

    def _subscribe(self, ws):
        global _next_subscription
        # The connection lease serializes the subscription gate; use real monotonic time.
        if self._stop.wait(max(0, _next_subscription-monotonic())):
            return False
        _next_subscription = monotonic() + 1.1
        ws.send(json.dumps(SUBSCRIBE))
        return True

    def _run(self):
        delay = 2
        attempt = 0

        def fail(exc):
            nonlocal delay
            if isinstance(exc, SubscriptionError) or (
                isinstance(exc, InvalidStatus) and exc.response.status_code == 429
            ):
                delay = max(10, delay)
            pause = delay + random.uniform(0, 1)
            self._disconnect(connection_message(exc), self._timer()+pause)
            return pause

        try:
            while not self._stop.is_set():
                if not _CONNECTION.acquire(timeout=.25):
                    continue
                healthy_since = None
                pause = None
                try:
                    if self._stop.is_set():
                        break
                    with self._lock:
                        if attempt:
                            self._reconnects += 1
                        self._retry_at = None
                    attempt += 1
                    with self._connect(URL, open_timeout=5, close_timeout=1,
                                       ping_interval=20, ping_timeout=10,
                                       max_size=1_000_000, max_queue=16) as ws:
                        try:
                            self._connected()
                            if not self._subscribe(ws):
                                break
                            since = self._timer()
                            while not self._stop.is_set():
                                try:
                                    raw = ws.recv(timeout=1)
                                except TimeoutError:
                                    raw = None
                                if raw is not None:
                                    self._accept(raw)
                                if self._silent(since):
                                    raise FeedError("Tidak ada pesan order book BTC selama 60 detik.")
                                with self._lock:
                                    if self._fresh(self._timer(), self._now()):
                                        if healthy_since is None:
                                            healthy_since = self._timer()
                                        elif self._timer()-healthy_since >= 60:
                                            delay = 2
                                    else:
                                        healthy_since = None
                        except Exception as exc:
                            # Invalidate immediately, before the socket close handshake.
                            if not self._stop.is_set():
                                pause = fail(exc)
                            raise
                except Exception as exc:
                    if self._stop.is_set():
                        break
                    if pause is None:
                        pause = fail(exc)
                else:
                    break
                finally:
                    _CONNECTION.release()
                if self._stop.wait(pause):
                    break
                delay = min(60, delay * 2)
        finally:
            with self._lock:
                self._valid = False
                self._transport, self._message = "idle", "Feed dihentikan."
                self._retry_at = None
