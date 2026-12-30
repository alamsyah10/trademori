from datetime import datetime, timedelta
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from http.client import HTTPConnection

import app
from trademori import market
from trademori.diagnostics import diagnose_orderbook, SAMPLE_SECONDS
from trademori.storage import Journal
from trademori.stream import OrderBookFeed
from test_stream import frame


class DiagnosticTests(TestCase):
    def setUp(self):
        self.at = datetime(2026, 1, 2, 20)
        self.t = 100
        self.feed = OrderBookFeed(clock=lambda:self.at, timer=lambda:self.t)

    def sample(self, wait):
        with patch.object(self.feed, "start") as start, patch.object(self.feed, "stop") as stop:
            r = diagnose_orderbook(feed_factory=lambda:self.feed, wait=wait)
            start.assert_called_once()
            stop.assert_called_once()
        return r

    def test_sample_success_requires_multiple_distinct_fresh_snapshots(self):
        def wait(seconds):
            self.assertEqual(seconds, SAMPLE_SECONDS)
            self.feed._accept(frame(self.at))
            self.at += timedelta(seconds=1)
            self.t += 1
            self.feed._accept(frame(self.at))
        result = self.sample(wait)
        self.assertTrue(result["ok"])
        self.assertEqual(result["feed"]["accepted"], 2)
        self.assertEqual(result["seconds"], 20)

    def test_duplicate_stale_data_is_not_a_socket_failure(self):
        def wait(seconds):
            self.feed._accept(frame(self.at))
            old = self.at
            self.at += timedelta(seconds=20)
            self.t += 20
            self.feed._accept(frame(old))
        r = self.sample(wait)
        self.assertFalse(r["ok"])
        self.assertEqual(r["feed"]["transport"], "connected")
        self.assertEqual(r["feed"]["quote_state"], "stale")
        self.assertEqual(r["feed"]["duplicates"], 1)

    def test_diagnostic_no_messages(self):
        result = self.sample(lambda _: self.feed._connected())
        self.assertFalse(result["ok"])
        self.assertEqual(result["feed"]["quote_state"], "waiting")

    def test_diagnostic_flapping_is_not_ok(self):
        def wait(_):
            self.feed._accept(frame(self.at))
            self.feed._disconnect("network")
            self.at += timedelta(seconds=1)
            self.feed._accept(frame(self.at))
        r = self.sample(wait)
        self.assertFalse(r["ok"])
        self.assertEqual(r["feed"]["quote_state"], "fresh")
        self.assertEqual(r["feed"]["failures"], 1)

    def test_diagnostic_always_releases_feed(self):
        with patch.object(self.feed, "start"), patch.object(self.feed, "stop") as stop:
            def interrupt(_):
                raise RuntimeError("test")
            with self.assertRaises(RuntimeError):
                diagnose_orderbook(feed_factory=lambda:self.feed, wait=interrupt)
            stop.assert_called_once()


class DiagnosticControlTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        journal = Journal(Path(folder)/"test.db")
        journal.initialize(market.now())
        self.enterContext(patch.multiple(app, paper=None, owner=None, journal=journal, diagnosing_ws=False))
        self.cfg = dict(capital="5000", fee="0.05", slip="0.05")

    def test_diagnostic_disallowed_during_paper(self):
        app.control("/start", self.cfg)
        with patch.object(app, "diagnose_orderbook") as probe, self.assertRaises(ValueError):
            app.check_websocket()
        probe.assert_not_called()

    def test_parallel_diagnostic_and_start_are_blocked(self):
        started, release = Event(), Event()
        def probe():
            started.set()
            release.wait(3)
            return {"ok": True, "message": "test"}
        results = []
        with patch.object(app, "diagnose_orderbook", side_effect=probe):
            t = Thread(target=lambda:results.extend(app.check_websocket()))
            t.start()
            try:
                self.assertTrue(started.wait(2))
                with self.assertRaises(ValueError):
                    app.check_websocket()
                with self.assertRaises(ValueError):
                    app.control("/start", self.cfg)
            finally:
                release.set()
                t.join(3)
            self.assertFalse(t.is_alive())
        self.assertEqual(results, [{"ok": True, "message": "test"}])
        self.assertFalse(app.diagnosing_ws)
        self.assertEqual(app.journal.recent(), [])
        self.assertTrue(app.control("/start", self.cfg)["active"])

    def test_failed_probe_unlocks_future_checks(self):
        with patch.object(app, "diagnose_orderbook", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                app.check_websocket()
        self.assertFalse(app.diagnosing_ws)
        self.assertTrue(app.control("/start", self.cfg)["active"])

    def test_websocket_diagnostic_http_requires_token_and_never_writes_journal(self):
        server = self.enterContext(app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler))
        thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

        def check(token):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.request("POST", "/check-ws", body="{}", headers={"X-Session":token})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        with patch.object(app, "diagnose_orderbook", return_value={"ok": True, "message":"test"}) as probe:
            self.assertEqual(check("")[0], 403)
            probe.assert_not_called()
            self.assertEqual(check(app.TOKEN), (200, [{"ok": True, "message":"test"}]))
            probe.assert_called_once()
        self.assertEqual(app.journal.recent(), [])
