"""Bounded, read-only public requests. Never log credentials or response bodies."""
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException
import json
import re
import random
import threading
import socket
import ssl
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "https://api.coin.z.com/public/v1/"
deadline = ContextVar("deadline", default=None)


@contextmanager
def network_budget(seconds=27):
    token = deadline.set(monotonic() + seconds)
    try:
        yield
    finally:
        deadline.reset(token)


class FeedError(ValueError):
    pass


def explain(exc):
    if isinstance(exc, HTTPError):
        code = exc.code
        exc.close()
        if code == 429:
            return "HTTP 429 · terlalu banyak permintaan. Hentikan sesi lain dan tunggu sebelum mencoba lagi.", False
        if code in (401, 403, 407, 451):
            return f"HTTP {code} · akses ditolak. Periksa jaringan atau kebijakan proxy. Data ini tidak memerlukan API key.", False
        if 500 <= code <= 599:
            return f"HTTP {code} · layanan atau gateway tidak tersedia. Coba lagi nanti.", True
        return f"HTTP {code} · permintaan ditolak. Periksa parameter dan tanggal.", False
    reason = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "TLS · sertifikat tidak dapat diverifikasi. Periksa waktu Windows dan sertifikat tepercaya di jaringan ini.", False
    if isinstance(reason, ssl.SSLError):
        return "TLS · koneksi aman gagal. Periksa pengaturan jaringan atau proxy.", False
    if isinstance(reason, socket.gaierror):
        return "DNS · api.coin.z.com tidak dapat ditemukan. Cek DNS dan koneksi internet.", True
    if isinstance(reason, TimeoutError):
        return "Timeout · respons terlalu lama. Periksa koneksi dan coba lagi.", True
    if isinstance(reason, (UnicodeError, json.JSONDecodeError)):
        return "Respons bukan JSON yang valid. Periksa halaman login Wi-Fi atau proxy.", True
    code = getattr(reason, "winerror", None) or getattr(reason, "errno", None)
    detail = f" ({code})" if code else ""
    return f"Koneksi jaringan gagal{detail}. Periksa internet atau proxy.", True


class RateLimiter:
    """One shared REST gate per process; WebSocket never uses this gate."""
    def __init__(self, interval=1.1):
        self.interval = interval
        self.lock = threading.Lock()
        self.next_request = 0.0
        self.cooldown_until = 0.0
        self.strikes = 0

    @contextmanager
    def request(self):
        limit = deadline.get()
        wait = 30 if limit is None else max(0, limit - monotonic())
        if not self.lock.acquire(timeout=wait):
            raise FeedError("REST · waktu antrean habis.")
        try:
            at = monotonic()
            if at < self.cooldown_until:
                raise FeedError(f"REST · rate limit aktif; tunggu {self.cooldown_until-at:.0f} dtk.")
            delay = max(0, self.next_request-at)
            if limit is not None and at + delay + .5 > limit:
                raise FeedError("REST · waktu pembaruan sesi habis.")
            if delay:
                sleep(delay)
            self.next_request = monotonic() + self.interval
            yield
        finally:
            self.lock.release()

    def limited(self, retry_after=None):
        # Called while holding the gate, before other requests can enter.
        self.strikes = min(self.strikes + 1, 5)
        pause = min(60, 5 * 2 ** (self.strikes-1) + random.uniform(0, 1))
        try:
            # Retry-After can be either delay-seconds or an HTTP date.
            from email.utils import parsedate_to_datetime
            from datetime import datetime, timezone
            delay = (int(retry_after) if str(retry_after).isdigit()
                     else (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
            pause = max(pause, delay)
        except (TypeError, ValueError, OverflowError, AttributeError):
            pass
        self.cooldown_until = monotonic() + pause

    def success(self):
        self.strikes = 0
        self.cooldown_until = 0.0


REST = RateLimiter()


def public(path):
    if not re.fullmatch(r"status|symbols|ticker\?symbol=BTC|klines\?symbol=BTC&interval=5min&date=\d{8}", path):
        raise FeedError("Hanya data publik BTC yang didukung.")
    label = path.split("?")[0]
    if label == "klines":
        label += " " + path[-8:]
    prefix = "GMO Coin · " + label + " · "
    req = Request(BASE + path, headers={"User-Agent": "Trademori/0.9.0", "Accept":"application/json",
                                        "Cache-Control":"no-cache"})
    for i in range(2):
        try:
            with REST.request():
                try:
                    data = _send(req)
                except HTTPError as exc:
                    if exc.code == 429:
                        REST.limited(exc.headers.get("Retry-After") if exc.headers else None)
                    raise
                if not isinstance(data, dict):
                    raise FeedError("Format respons API berubah.")
                if data.get("status") != 0:
                    messages = data.get("messages")
                    codes = [str(m.get("message_code")) for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
                    if "ERR-5003" in codes:
                        REST.limited()
                        raise FeedError("API rate limit (ERR-5003) · cooldown bersama aktif.")
                    code = codes[0] if codes else str(data.get("status", "unknown"))
                    safe = code if re.fullmatch(r"[0-9A-Za-z_-]{1,32}", code) else "unknown"
                    raise FeedError(f"API menolak permintaan ({safe}).")
                if data.get("data") is None:
                    raise FeedError("Kolom data tidak tersedia.")
                REST.success()
                return data["data"]
        except FeedError as exc:
            raise FeedError(prefix + str(exc)) from exc
        except (OSError, HTTPException, json.JSONDecodeError, UnicodeError) as exc:
            msg, retry = explain(exc)
            if i == 0 and retry:
                sleep(0.7)
                continue
            raise FeedError(prefix + msg) from exc


def _send(req):
    limit = deadline.get()
    remaining = 10 if limit is None else min(10, limit-monotonic())
    if remaining < .5:
        raise FeedError("Timeout · waktu pembaruan sesi habis.")
    with urlopen(req, timeout=remaining) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise FeedError("Respons terlalu besar.")
    return json.loads(raw)
