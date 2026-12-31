"""Forward simulator driven by the backend worker."""
from datetime import timedelta
from dataclasses import asdict
from uuid import uuid4

from . import market
from .feed import FeedError
from .model import BARS, STEP
from .execution import buy, sell
from .strategy import LAST_SIGNAL, Strategy, explain
from .stream import MAX_AGE


class Session:
    def __init__(self, cfg, at, strategy=Strategy()):
        self.remaining = 1
        self.base_cfg = cfg
        self.depth_path = None
        self.sample_at = None
        self.imbalance = None
        self.strategy = strategy
        self.cfg = cfg
        self.start = at.replace(minute=at.minute // 5 * 5, second=0, microsecond=0) + STEP
        self.end = self.start + BARS * STEP
        self.last = at
        self.pos = self.trade = self.last_bid = None
        self.count = 0
        self.active = True
        self.journal_id = uuid4().hex
        self.events = []
        self.books = {}
        self.check_entry = None
        self.decision = None
        self.saved_events = 0
        self.status = "running"
        self.entry_position = None
        self.failure = None
        self.retry_since = None
        self.stream = None
        self.final_feed = None
        self.entry_generation = None
        self.note(at, "Sesi kertas dimulai. Menunggu candle penuh pertama.", "start")

    def note(self, at, msg, kind="candle"):
        self.events.append((at, kind, msg))

    def finish(self, at, reason, bid=None, *, status="completed"):
        self.active = False
        self.status = status
        if self.pos and bid:
            self.entry_position = self.pos
            self.trade = sell(self.pos, bid, reason, at, self.cfg)
            self.pos = None
        if self.pos:
            self.status = "unresolved"
            self.last_bid = None
            reason += " · posisi belum terselesaikan; tidak ada harga penutupan valid"
        if self.stream and self.final_feed is None:
            # Freeze the session's counters before the worker closes the socket.
            stats = self.stream.snapshot()
            self.final_feed = dict(stats, ended_transport=stats["transport"],
                                   ended_quote_state=stats["quote_state"], transport="idle",
                                   state="idle", quote_state="unavailable", retry_in=None,
                                   message="Sesi berakhir.")
            summary = (f"WebSocket order book · frame {stats['frames']} · snapshot valid {stats['accepted']}"
                       f" · duplikat {stats['duplicates']} · ditolak {stats['rejected']}"
                       f" · reconnect {stats['reconnects']} · kegagalan {stats['failures']}"
                       f" · jeda harga {stats['gaps']}")
            if stats["last_error"]:
                summary += " · kejadian terakhir: " + stats["last_error"]
            self.note(at, summary, "feed_summary")
        self.note(at, reason, "exit" if self.trade else self.status)
        return self.report()

    def connection_error(self, at, reason):
        if not self.failure:
            self.note(at, "Menunggu pemulihan data · " + reason, "feed_error")
            self.retry_since = at
        self.failure = reason
        self.last_bid = None
        if self.pos or at >= self.end or not 0 <= (at-self.retry_since).total_seconds() < 120:
            return self.finish(at, "Sesi dihentikan demi keamanan · " + reason, status="interrupted")
        return self.report()

    def report(self):
        feed = (self.stream.snapshot() if self.stream and self.active else self.final_feed)
        if feed is None:
            feed = dict(source="websocket", channel="orderbooks", state="connecting" if self.active else "idle",
                        transport="connecting" if self.active else "idle", quote_state="unavailable",
                        age=None, frame_age=None, snapshot_age=None, reconnects=0, failures=0,
                        frames=0, accepted=0, duplicates=0, rejected=0, gaps=0, retry_in=None,
                        message="Menunggu feed." if self.active else "Sesi tidak aktif.", last_error=None)
        bid = self.last_bid
        if self.active and self.stream:
            try:
                self._check_quote()
            except FeedError:
                bid = None
        estimate = sell(self.pos, bid, "", self.last, self.cfg)["net"] if self.pos and bid else None
        notes = [f"{at:%H:%M:%S}  {msg}" for at, _, msg in reversed(self.events)]
        return dict(**self.strategy.describe(), config=asdict(self.cfg), active=self.active,
                    remaining=self.remaining, imbalance=self.imbalance, decision=self.decision, notes=notes, bid=bid, feed=feed,
                    start=self.start.strftime("%H:%M"), end=self.end.strftime("%H:%M"),
                    updated=self.last.strftime("%H:%M:%S"), count=self.count,
                    position=asdict(self.pos) if self.pos else None, trade=self.trade,
                    estimate=estimate, failure=self.failure, unresolved=bool(self.pos and not self.active))

    def _signal_window(self, elapsed):
        first = self.start - self.strategy.warmup * STEP
        cutoff = self.start + elapsed * STEP
        day = market.exchange_day(first)
        last = market.exchange_day(cutoff - STEP)
        book = {}
        while day <= last:
            for bar in (market.cached_day(day) if self.stream else market.day_bars(day)):
                if first <= bar.time < cutoff:
                    if bar.time in book:
                        return None
                    book[bar.time] = bar
            day += timedelta(days=1)
        return market.closed_window(book, first, self.strategy.warmup + elapsed)

    def _check_quote(self):
        q = self.stream.quote()
        if self.pos and q.generation != self.entry_generation:
            raise FeedError("GMO Coin · WebSocket · ada jeda data saat posisi terbuka.")
        return q

    def stop_manual(self, at):
        if self.pos and not self.failure:
            if self.stream:
                try:
                    if not 0 <= (at-self.last).total_seconds() <= MAX_AGE:
                        raise FeedError("Worker melewatkan pembaruan harga.")
                    q = self._check_quote()
                    self.books["SELL"] = q
                    self.last, self.last_bid = at, q.bid
                    return self.finish(at, "Stop manual (bid WebSocket)", q.bid, status="stopped")
                except FeedError as exc:
                    return self.connection_error(at, str(exc))
            if 0 <= (at-self.last).total_seconds() < 20:
                return self.finish(at, "Stop manual (bid terakhir)", self.last_bid, status="stopped")
        return self.finish(at, "Dihentikan manual", status="stopped")

    def _max_gap(self):
        if self.stream and self.pos:
            return MAX_AGE
        return 150 if self.failure and not self.pos else 45

    def tick(self, stream=None):
        if not self.active:
            return self.report()
        if stream is not None:
            self.stream = stream
        at = market.now()
        if not 0 <= (at-self.last).total_seconds() <= self._max_gap():
            return self.finish(at, "Koneksi atau jam terputus", status="interrupted")
        if self.stream:
            self._check_quote()
        # Fetch candles only for decisions, never replay a missed entry.
        elapsed = (at - self.start - timedelta(seconds=4)) // STEP
        bars = []
        if not self.pos and self.count < elapsed <= LAST_SIGNAL:
            if elapsed != self.count + 1:
                return self.finish(at, "Candle terlewat", status="interrupted")
            cutoff = self.start + elapsed * STEP
            if self.stream and (at-cutoff).total_seconds() > 45:
                return self.finish(at, "Batas waktu sinyal terlewat", status="interrupted")
            bars = self._signal_window(elapsed)
            if bars is None:
                reason = ("Data pemanasan atau candle sesi tidak lengkap" if self.strategy.warmup
                          else "Data candle belum lengkap")
                raise FeedError(reason)
        triggered = bool(bars and self.strategy.triggered(bars[:self.strategy.warmup], bars[self.strategy.warmup:]))
        if self.stream:
            # No REST price/status polling. Check market OPEN only before virtual entry.
            q = self._check_quote()
            if bars and q.stamp < cutoff and (market.now()-cutoff).total_seconds() <= 45:
                raise FeedError("Menunggu snapshot order book setelah penutupan candle.")
            if triggered:
                market.status()
                q = self._check_quote()
            ask, bid, stamp = q.ask, q.bid, q.stamp
        else:
            # Explicit offline/legacy callers can supply the existing REST fixture.
            ask, bid, stamp = market.quotes()
        at = market.now()
        if not 0 <= (at-self.last).total_seconds() <= self._max_gap():
            return self.finish(at, "Koneksi atau jam terputus", status="interrupted")
        if self.failure and not 0 <= (at-self.retry_since).total_seconds() < 120:
            return self.finish(at, "Batas waktu koneksi ulang habis", status="interrupted")
        if self.failure:
            self.note(at, "Data pulih", "recovered")
            self.failure = self.retry_since = None
        self.last, self.last_bid = at, bid
        if self.pos:
            if self.stream and (bid <= self.pos.stop or bid >= self.pos.target or at >= self.end):
                self.books["SELL"] = q
            if bid <= self.pos.stop:
                return self.finish(at, "Stop", bid)
            if bid >= self.pos.target:
                return self.finish(at, "Target", bid)
            if self.strategy.name == 'adaptive':
                from .adaptive import trail
                self.pos = trail(self.pos,bid,self.cfg)
            if at >= self.end:
                return self.finish(at, "Akhir sesi", bid)
        elif elapsed > LAST_SIGNAL:
            return self.finish(at, "Batas waktu masuk, tanpa transaksi")
        elif bars:
            if stamp < cutoff or (at-cutoff).total_seconds() > 45:
                return self.finish(at, "Kuotasi tidak sesuai dengan waktu sinyal", status="interrupted")
            self.count = elapsed
            if self.strategy.name == 'adaptive':
                from .adaptive import signal as decide, dynamic
                from .depth import imbalance
                ctx = decide(bars[-60:])
                if not self.stream:
                    raise FeedError("Mode adaptif memerlukan order book")
                self.imbalance = imbalance(q)
                triggered = triggered and self.imbalance >= 0
                signal = triggered
                details = (f"{ctx['state']} · {ctx['choice']} · ADX {ctx['adx']:.1f} · "
                           f"ATR {ctx['atr']:.1f} · imbalance {self.imbalance:.3f}")
                if triggered:
                    self.cfg = dynamic(self.base_cfg,ctx,bars[-1].close)
            else:
                details, signal = explain(self.strategy, bars)
            self.decision = f"Candle {elapsed}/{LAST_SIGNAL} · " + ("Sinyal beli" if signal else "Tunggu") + " · " + details
            self.note(at, self.decision, "decision")
            if triggered:
                if self.check_entry:
                    try:
                        self.check_entry(at, ask, bid)
                    except ValueError as exc:
                        return self.finish(at, str(exc), status="stopped")
                self.pos, reason = buy(at, ask, self.cfg.capital, self.cfg)
                if not self.pos:
                    return self.finish(at, reason)
                if self.stream:
                    self.entry_generation = q.generation
                    self.books["BUY"] = q
                self.note(at, f"Beli simulasi {self.pos.units} BTC. Menunggu exit.", "entry")
            elif elapsed == LAST_SIGNAL:
                return self.finish(at, "Tanpa sinyal")
        return self.report()
