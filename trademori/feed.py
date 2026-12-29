"""Bounded, read-only public requests. Never log credentials or response bodies."""
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException
import json
import re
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


def public(path):
    if not re.fullmatch(r"status|ticker\?symbol=BTC|klines\?symbol=BTC&interval=5min&date=\d{8}", path):
        raise FeedError("Hanya data publik BTC yang didukung.")
    label = path.split("?")[0]
    if label == "klines":
        label += " " + path[-8:]
    prefix = "GMO Coin · " + label + " · "
    req = Request(BASE + path, headers={"User-Agent": "Trademori/0.1.2", "Accept":"application/json",
                                        "Cache-Control":"no-cache"})
    for i in range(2):
        limit = deadline.get()
        remaining = 10 if limit is None else min(10, limit-monotonic())
        if remaining < 0.5:
            raise FeedError(prefix + "Timeout · waktu pembaruan sesi habis. Mulai ulang saat koneksi stabil.")
        try:
            with urlopen(req, timeout=remaining) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise FeedError(prefix + "Respons terlalu besar.")
            result = json.loads(raw)
        except (OSError, HTTPException, json.JSONDecodeError, UnicodeError) as exc:
            msg, retry = explain(exc)
            if i == 0 and retry:
                sleep(0.7)
                continue
            raise FeedError(prefix + msg) from exc
        if not isinstance(result, dict):
            raise FeedError(prefix + "Format respons API berubah.")
        if result.get("status") != 0:
            messages = result.get("messages")
            first = messages[0] if isinstance(messages, list) and messages else None
            code = first.get("message_code") if isinstance(first, dict) else None
            code = str(code or result.get("status", "unknown"))
            safe = code if re.fullmatch(r"[0-9A-Za-z_-]{1,32}", code) else "unknown"
            raise FeedError(prefix + f"API menolak permintaan ({safe}).")
        if result.get("data") is None:
            raise FeedError(prefix + "Kolom data tidak tersedia.")
        return result["data"]
