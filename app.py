"""Run a loopback-only, paper-only dashboard with Python 3.11+."""
from datetime import date, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
from pathlib import Path
from secrets import token_urlsafe
import threading
import webbrowser

from trademori import backtest, market
from trademori.model import Settings
from trademori.feed import network_budget, FeedError
from trademori.paper import Session

ROOT = Path(__file__).parent.resolve()
WEB = ROOT / "web"
TOKEN = token_urlsafe(24)
LOCK = threading.Lock()
paper = None
owner = None


def encode(x):
    return float(x) if isinstance(x, Decimal) else str(x)


def history(data):
    cfg = Settings.form(data)
    hour = int(data["hour"])
    if not 6 <= hour <= 22:
        raise ValueError("Jam awal harus antara 06 dan 22 JST.")
    source = data["source"]
    days = None
    if source == "demo":
        bars = market.demo(hour)
    elif source == "csv":
        bars = market.from_csv(data["csv"])
    elif source == "gmo":
        last = date.fromisoformat(data["end"]) if data.get("end") else market.now().date()-timedelta(days=1)
        bars, days = market.history(int(data["days"]), last)
    else:
        raise ValueError("Sumber data tidak didukung.")
    result = backtest.simulate(bars, hour, cfg, days)
    stress = Settings(cfg.capital, cfg.step, cfg.fee, cfg.slip * 2)
    result["stress"] = backtest.simulate(bars, hour, stress, days)["balance"] - cfg.capital
    return result


def worker_step():
    with LOCK:
        if not paper or not paper.active:
            return
        try:
            with network_budget():
                paper.tick()
        except FeedError as exc:
            paper.connection_error(market.now(), str(exc))
        except Exception:
            import logging
            logging.exception("Paper worker failed")
            paper.finish(market.now(), "Kesalahan internal worker")


def worker(stop):
    while not stop.is_set():
        worker_step()
        stop.wait(10)


def control(action, data):
    global paper, owner
    with LOCK:
        at = market.now()
        if action == "/start":
            if paper and (paper.active or paper.pos):
                raise ValueError("Sesi masih aktif atau posisi belum terselesaikan. Periksa sesi sebelumnya.")
            paper = Session(Settings.form(data), at)
            owner = token_urlsafe(20)
        elif action == "/current":
            return dict(paper.report(), id=owner) if paper else None
        elif not paper or owner != data.get("id"):
            raise ValueError("Sesi tidak ditemukan. Mulai kembali.")
        if action == "/stop" and paper.active:
            if paper.pos and not paper.failure and 0 <= (at-paper.last).total_seconds() < 20:
                paper.finish(at, "Stop manual (bid terakhir)", paper.last_bid)
            else:
                paper.finish(at, "Dihentikan manual")
        return dict(paper.report(), id=owner)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, mime="application/json", code=200):
        if mime == "application/json":
            body = json.dumps(body, default=encode).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get("Host") == "127.0.0.1:%d" % self.server.server_port

    def do_GET(self):
        if not self.local():
            return self.reply({}, code=403)
        if self.path == "/healthz":
            return self.reply({"status": "ok"})
        files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css")}
        if self.path not in files:
            return self.reply({}, code=404)
        path, mime = files[self.path]
        body = (WEB/path).read_bytes().replace(b"__TOKEN__", TOKEN.encode())
        self.reply(body, mime)

    def do_POST(self):
        if not self.local() or self.headers.get("X-Session") != TOKEN:
            return self.reply({"error":"Muat ulang halaman."}, code=403)
        try:
            length = int(self.headers.get("Content-Length","0"))
            if length <= 0 or length > 6_000_000:
                raise ValueError("Ukuran data tidak didukung. Maksimum CSV 5 MB.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Format permintaan tidak valid.")
            if self.path == "/check":
                result = market.diagnose()
            elif self.path == "/test":
                result = history(data)
            elif self.path in ("/start","/tick","/stop","/current"):
                result = control(self.path, data)
            else:
                return self.reply({}, code=404)
        except ValueError as exc:
            return self.reply({"error":str(exc)}, code=400)
        except Exception:
            return self.reply({"error":"Data tidak dapat diproses. Cek format dan koneksi."},code=400)
        self.reply(result)


if __name__ == "__main__":
    import sys
    if "--check" in sys.argv:
        results = market.diagnose()
        for probe in results:
            print(probe["message"])
        sys.exit(0 if all(probe["ok"] for probe in results) else 1)
    host = os.environ.get("TRADEMORI_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "0.0.0.0"):
        sys.exit("TRADEMORI_HOST must be 127.0.0.1 or 0.0.0.0")

    def terminate(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    with ThreadingHTTPServer((host, 8765), Handler) as srv:
        url = "http://127.0.0.1:8765/"
        print(f"Trademori 0.1.3  {url}  |  Simulasi saja. Tekan Ctrl+C untuk berhenti.",flush=True)
        if os.environ.get("TRADEMORI_NO_BROWSER") != "1" and host == "127.0.0.1":
            threading.Timer(.4, webbrowser.open, args=[url]).start()
        stop = threading.Event()
        thread = threading.Thread(target=worker, args=(stop,), daemon=True)
        thread.start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("Selesai.")
        finally:
            stop.set()
            thread.join(timeout=30)
