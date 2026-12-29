"""Forward simulator driven by the backend worker."""
from datetime import timedelta
from dataclasses import asdict
from uuid import uuid4

from . import market
from .model import BARS, STEP
from .execution import buy, sell
from .strategy import breakout


class Session:
    def __init__(self, cfg, at):
        self.cfg = cfg
        self.start = at.replace(minute=at.minute // 5 * 5, second=0, microsecond=0) + STEP
        self.end = self.start + BARS * STEP
        self.last = at
        self.pos = self.trade = self.last_bid = None
        self.count = 0
        self.active = True
        self.journal_id = uuid4().hex
        self.events = []
        self.saved_events = 0
        self.status = "running"
        self.entry_position = None
        self.failure = None
        self.retry_since = None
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
        self.note(at, reason, "exit" if self.trade else self.status)
        return self.report()

    def connection_error(self, at, reason):
        if not self.failure:
            self.note(at, "Mencoba koneksi ulang · " + reason, "feed_error")
            self.retry_since = at
        self.failure = reason
        self.last_bid = None
        if self.pos or at >= self.end or not 0 <= (at-self.retry_since).total_seconds() < 120:
            return self.finish(at, "Sesi dihentikan demi keamanan · " + reason, status="interrupted")
        return self.report()

    def report(self):
        estimate = None
        if self.pos and self.last_bid:
            estimate = sell(self.pos, self.last_bid, "", self.last, self.cfg)["net"]
        notes = [f"{at:%H:%M:%S}  {msg}" for at, _, msg in reversed(self.events)]
        return dict(active=self.active, notes=notes, bid=self.last_bid,
                    start=self.start.strftime("%H:%M"), end=self.end.strftime("%H:%M"),
                    updated=self.last.strftime("%H:%M:%S"), count=self.count,
                    position=asdict(self.pos) if self.pos else None, trade=self.trade,
                    estimate=estimate, failure=self.failure, unresolved=bool(self.pos and not self.active))

    def tick(self):
        if not self.active:
            return self.report()
        at = market.now()
        if not 0 <= (at-self.last).total_seconds() <= (150 if self.failure and not self.pos else 45):
            return self.finish(at, "Koneksi atau jam terputus", status="interrupted")
        # Fetch candles only for decisions, never replay a missed entry.
        elapsed = (at - self.start - timedelta(seconds=4)) // STEP
        bars = []
        if not self.pos and self.count < elapsed <= 18:
            if elapsed != self.count + 1:
                return self.finish(at, "Candle terlewat", status="interrupted")
            d = (self.start - timedelta(hours=6)).date()
            last_day = (self.start + (elapsed-1)*STEP - timedelta(hours=6)).date()
            items = market.day_bars(d)
            if last_day != d:
                items.extend(market.day_bars(last_day))
            cutoff = self.start + elapsed * STEP
            bars = sorted((b for b in items if self.start <= b.time < cutoff), key=lambda b:b.time)
            if len(bars) != elapsed or any(b.time != self.start+i*STEP or b.volume <= 0
                                          for i,b in enumerate(bars)):
                from .feed import FeedError
                raise FeedError("Data candle belum lengkap")
        ask, bid, stamp = market.quotes()
        at = market.now()
        if not 0 <= (at-self.last).total_seconds() <= (150 if self.failure and not self.pos else 45):
            return self.finish(at, "Koneksi atau jam terputus", status="interrupted")
        if self.failure and not 0 <= (at-self.retry_since).total_seconds() < 120:
            return self.finish(at, "Batas waktu koneksi ulang habis", status="interrupted")
        if self.failure:
            self.note(at, "Koneksi pulih", "recovered")
            self.failure = self.retry_since = None
        self.last, self.last_bid = at, bid
        if self.pos:
            if bid <= self.pos.stop:
                return self.finish(at, "Stop", bid)
            if bid >= self.pos.target:
                return self.finish(at, "Target", bid)
            if at >= self.end:
                return self.finish(at, "Akhir sesi", bid)
        elif elapsed > 18:
            return self.finish(at, "Batas waktu masuk, tanpa transaksi")
        elif bars:
            if stamp < cutoff or (at-cutoff).total_seconds() > 45:
                return self.finish(at, "Kuotasi tidak sesuai dengan waktu sinyal", status="interrupted")
            self.count = elapsed
            if breakout(bars):
                self.pos, reason = buy(at, ask, self.cfg.capital, self.cfg)
                if not self.pos:
                    return self.finish(at, reason)
                self.note(at, f"Beli simulasi {self.pos.units} BTC. Menunggu exit.", "entry")
            elif elapsed == 18:
                return self.finish(at, "Tanpa sinyal")
            else:
                self.note(at, f"Candle {elapsed} ditutup. " +
                          ("Membentuk rentang awal." if elapsed <= 3 else "Belum ada sinyal."))
        return self.report()
