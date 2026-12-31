"""Run a loopback-only, paper-only dashboard with Python 3.11+."""
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import re
import signal
import sqlite3
from pathlib import Path
from secrets import token_urlsafe
import threading
from time import monotonic
from trademori.ops import exclusive
from urllib.parse import parse_qsl
import webbrowser

from trademori import lab, analytics, backtest, comparison, market
from trademori.model import Settings
from trademori.feed import network_budget, FeedError
from trademori.paper import Session
from trademori.storage import Journal
from trademori.stream import OrderBookFeed
from trademori.diagnostics import diagnose_orderbook
from trademori.strategy import select, catalog

ROOT = Path(__file__).parent.resolve()
WEB = ROOT / "web"
TOKEN = token_urlsafe(24)
LOCK = threading.Lock()
paper = None
owner = None
diagnosing_ws = False
heartbeat = None
journal = Journal(ROOT / "data" / "trademori.db")
STORAGE_ERROR = "Jurnal SQLite belum tersimpan. Periksa ruang disk dan izin folder data. Jangan restart dulu."


def encode(x):
    return float(x) if isinstance(x, Decimal) else str(x)


def historical_inputs(data, warmup):
    hour = int(data["hour"])
    if not 6 <= hour <= 22:
        raise ValueError("Jam awal harus antara 06 dan 22 JST.")
    source = data["source"]
    days = None
    if source == "demo":
        bars = market.demo(hour, warmup)
    elif source == "csv":
        bars = market.from_csv(data["csv"])
    elif source == "gmo":
        last = date.fromisoformat(data["end"]) if data.get("end") else market.now().date()-timedelta(days=1)
        bars, days = market.history(int(data["days"]), last, hour=hour, warmup=warmup)
    else:
        raise ValueError("Sumber data tidak didukung.")
    return bars, hour, days


def history(data):
    cfg = Settings.form(data)
    strategy = select(data)
    bars, hour, days = historical_inputs(data, strategy.warmup)
    result = backtest.simulate(bars, hour, cfg, days, strategy=strategy)
    result.update(strategy.describe())
    stress = replace(cfg, slip=cfg.slip * 2)
    result["stress"] = backtest.simulate(bars, hour, stress, days, strategy=strategy)["balance"] - cfg.capital
    return result


def compare_history(data):
    cfg = Settings.form(data)
    warmup = max(rule.warmup for rule in comparison.default_strategies())
    bars, hour, days = historical_inputs(data, warmup)
    result = comparison.compare(bars, hour, cfg, days)
    return dict(result, source=data["source"])


def save_paper():
    # Called under LOCK. Never run another tick with an unrecorded transition.
    try:
        journal.save(paper)
    except sqlite3.Error:
        logging.exception("Could not write paper journal")
        if paper.active:
            paper.finish(market.now(), STORAGE_ERROR, status="interrupted")
        paper.failure = STORAGE_ERROR
        return False
    if paper.failure == STORAGE_ERROR:
        paper.failure = None
    return True


def new_paper(cfg, at, rule, remaining):
    if type(remaining) is not int or not 1 <= remaining <= 12:
        raise ValueError("Jumlah sesi harus 1 sampai 12")
    candidate = Session(cfg, at, rule)
    candidate.remaining = remaining
    candidate.check_entry = journal.check_entry
    if rule.name == "adaptive":
        candidate.depth_path = journal.path.with_name("depth.db")
    journal.save(candidate)
    return candidate


def worker_step(stream=None, expected=None):
    global paper
    with LOCK:
        if not paper or (expected is not None and paper is not expected):
            return
        if not paper.active:
            if paper.saved_events < len(paper.events):
                save_paper()
            return
        try:
            with network_budget():
                if journal.halted():
                    paper.note(market.now(), "Halt manual", "risk")
                    paper.stop_manual(market.now())
                else:
                    paper.tick(stream)
                    if (paper.active and paper.depth_path and stream and
                            (paper.sample_at is None or (paper.last-paper.sample_at).total_seconds() >= 10)):
                        from trademori.depth import record
                        paper.imbalance = record(paper.depth_path, paper.journal_id, stream.quote())
                        paper.sample_at = paper.last
        except FeedError as exc:
            paper.connection_error(market.now(), str(exc))
        except Exception:
            logging.exception("Paper worker failed")
            paper.finish(market.now(), "Kesalahan internal worker", status="interrupted")
        if (save_paper() and paper.status == "completed" and not paper.pos
                and paper.remaining > 1 and not paper.failure):
            try:
                paper = new_paper(paper.base_cfg, market.now(), paper.strategy, paper.remaining-1)
            except (ValueError, sqlite3.Error) as exc:
                paper.failure = "Rangkaian berhenti · "+str(exc)


def worker(stop):
    global heartbeat
    current, feed = None, None
    try:
        while not stop.is_set():
            heartbeat = monotonic()
            with LOCK:
                candidate = paper if paper and paper.active else None
            if candidate is not current:
                if feed:
                    feed.stop()
                current = candidate
                feed = OrderBookFeed() if candidate else None
                if feed:
                    feed.start()
            if current is not None:
                worker_step(feed, expected=current)
            else:
                # Retry unsaved terminal events; never tick a newly started session via REST.
                with LOCK:
                    if paper and not paper.active and paper.saved_events < len(paper.events):
                        save_paper()
            stop.wait(1)
    finally:
        if feed:
            feed.stop()


def control(action, data):
    global paper, owner
    with LOCK:
        at = market.now()
        if action == "/start":
            if lab.status()["status"] == "running":
                raise ValueError("Tunggu riset selesai.")
            if diagnosing_ws:
                raise ValueError("Tunggu pemeriksaan WebSocket selesai.")
            if paper and (paper.active or paper.pos):
                raise ValueError("Sesi masih aktif atau posisi belum terselesaikan. Periksa sesi sebelumnya.")
            if paper and not save_paper():
                raise ValueError(STORAGE_ERROR)
            from trademori.adaptive import AdaptivePaper
            rule = AdaptivePaper() if data.get("adaptive") is True else select(data)
            try:
                candidate = new_paper(Settings.form(data), at, rule, data.get("cycles", 1))
            except sqlite3.Error as exc:
                logging.exception("Could not start paper journal")
                raise ValueError("Gagal memulai sesi. Periksa database SQLite.") from exc
            paper = candidate
            owner = token_urlsafe(20)
        elif action == "/current":
            return dict(paper.report(), id=owner) if paper else None
        elif not paper or owner != data.get("id"):
            raise ValueError("Sesi tidak ditemukan. Mulai kembali.")
        if action == "/stop" and paper.active:
            paper.stop_manual(at)
            save_paper()
        return dict(paper.report(), id=owner)


def check_websocket():
    global diagnosing_ws
    with LOCK:
        if diagnosing_ws or (paper and paper.active):
            raise ValueError("Hentikan sesi aktif atau tunggu pemeriksaan WebSocket sebelumnya.")
        diagnosing_ws = True
    try:
        return [diagnose_orderbook()]
    finally:
        with LOCK:
            diagnosing_ws = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, mime="application/json", code=200):
        if mime == "application/json":
            body = json.dumps(body, default=encode).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if mime == "text/csv":
            self.send_header("Content-Disposition", 'attachment; filename="trademori-sessions.csv"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get("Host") == "127.0.0.1:%d" % self.server.server_port

    def journal_read(self):
        if self.headers.get("X-Session") != TOKEN:
            return self.reply({"error": "Muat ulang halaman."}, code=403)
        route, _, query = self.path.partition("?")
        listing = route == "/api/sessions"
        export = route == "/api/sessions.csv"
        match = re.fullmatch(r"/api/sessions/([0-9a-f]{32})", route)
        if not (listing or export or match):
            return self.reply({"error": "Alamat tidak ditemukan."}, code=404)
        try:
            pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
            params = dict(pairs)
            page = params.pop("page", "1") if listing else "1"
            if (len(pairs) != len(dict(pairs)) or params.keys() - {"start", "end", "status", "strategy"}
                    or (match and pairs) or not re.fullmatch("[1-9][0-9]{0,8}", page)):
                raise ValueError("Parameter riwayat tidak valid.")
            with journal.snapshot() as db:
                if listing:
                    result = analytics.sessions(db, page=int(page), **params)
                elif export:
                    result = analytics.export_csv(db, **params)
                else:
                    result = analytics.detail(db, match[1])
        except ValueError as exc:
            return self.reply({"error": str(exc)}, code=400)
        except sqlite3.Error:
            logging.exception("Could not read paper journal")
            return self.reply({"error": "Jurnal tidak dapat dibaca. Coba lagi."}, code=503)
        if result is None:
            return self.reply({"error": "Sesi tidak ditemukan."}, code=404)
        self.reply(result, "text/csv" if export else "application/json")

    def do_GET(self):
        if not self.local():
            return self.reply({}, code=403)
        if self.path == "/api/strategies":
            if self.headers.get("X-Session") != TOKEN:
                return self.reply({"error": "Muat ulang halaman."}, code=403)
            return self.reply(catalog())
        if self.path.startswith("/api/"):
            return self.journal_read()
        if self.path == "/healthz":
            if heartbeat is not None and monotonic()-heartbeat > 60:
                return self.reply({"status": "worker_stalled"}, code=503)
            try:
                with journal.snapshot() as db:
                    db.execute("SELECT 1 FROM sessions LIMIT 1")
            except sqlite3.Error:
                return self.reply({"status": "journal_unavailable"}, code=503)
            return self.reply({"status": "ok"})
        files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/lab.js": ("lab.js", "text/javascript"),
                 "/journal.js": ("journal.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css")}
        if self.path not in files:
            return self.reply({}, code=404)
        path, mime = files[self.path]
        body = (WEB/path).read_bytes().replace(b"__TOKEN__", TOKEN.encode())
        self.reply(body, mime)

    def discard_denied_body(self):
        # A close with unread POST bytes can reset the TCP connection on Windows.
        # Bound the work, never parse unauthorized content or wait for 100-continue.
        self.close_connection = True
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or "Transfer-Encoding" in self.headers or "Expect" in self.headers:
            return
        if not re.fullmatch(r"[0-9]{1,5}", lengths[0]) or not 0 < int(lengths[0]) <= 65536:
            return
        from time import monotonic
        remaining = int(lengths[0])
        previous = self.connection.gettimeout()
        deadline = monotonic() + 0.5
        try:
            while remaining:
                budget = deadline - monotonic()
                if budget <= 0:
                    break
                self.connection.settimeout(budget)
                chunk = self.rfile.read1(remaining)
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass
        finally:
            self.connection.settimeout(previous)

    def do_POST(self):
        if not self.local() or self.headers.get("X-Session") != TOKEN:
            self.discard_denied_body()
            return self.reply({"error":"Muat ulang halaman."}, code=403)
        try:
            length = int(self.headers.get("Content-Length","0"))
            if length <= 0 or length > 6_000_000:
                raise ValueError("Ukuran data tidak didukung. Maksimum CSV 5 MB.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Format permintaan tidak valid.")
            if self.path == "/lab/catalog":
                result = lab.catalog(data.get("id"))
            elif self.path == "/lab/status":
                result = lab.status()
            elif self.path == "/lab/start":
                with LOCK:
                    if diagnosing_ws or (paper and paper.active):
                        raise ValueError("Tunggu simulasi atau diagnostik selesai.")
                    result = lab.start(data)
            elif self.path in ("/risk", "/halt"):
                from trademori.risk import change, evaluate
                with journal._connect(readonly=self.path == "/risk") as db:
                    if self.path == "/halt":
                        db.execute("BEGIN IMMEDIATE")
                        change(db, market.now(), "halt", "Dashboard")
                    result = evaluate(db, market.now())
            elif self.path == "/check":
                result = market.diagnose()
            elif self.path == "/check-ws":
                result = check_websocket()
            elif self.path == "/test":
                result = history(data)
            elif self.path == "/compare":
                result = compare_history(data)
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
    if "--history" in sys.argv:
        if not journal.path.exists():
            sys.exit("Database belum tersedia. Jalankan server Trademori dahulu.")
        for row in journal.recent():
            print(json.dumps(row, ensure_ascii=True))
        sys.exit(0)
    if "--check-ws" in sys.argv:
        result = diagnose_orderbook()
        print(json.dumps(result, ensure_ascii=True))
        sys.exit(0 if result["ok"] else 1)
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
    with exclusive(journal.path), ThreadingHTTPServer((host, 8765), Handler) as srv:
        journal.initialize(market.now())
        url = "http://127.0.0.1:8765/"
        print(f"Trademori 0.9.9  {url}  |  Simulasi saja. Tekan Ctrl+C untuk berhenti.",flush=True)
        if os.environ.get("TRADEMORI_NO_BROWSER") != "1" and host == "127.0.0.1":
            threading.Timer(.4, webbrowser.open, args=[url]).start()
        stop = threading.Event()
        thread = threading.Thread(target=worker, args=(stop,), daemon=True)
        heartbeat = monotonic()
        thread.start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("Selesai.")
        finally:
            stop.set()
            thread.join(timeout=30)
