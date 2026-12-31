"""Offline API coverage for the comparison endpoint."""
from datetime import date
from http.client import HTTPConnection
import json
from threading import Thread
import unittest
from unittest.mock import patch

import app
from trademori import market


class ComparisonApiTests(unittest.TestCase):
    def setUp(self):
        self.server = self.enterContext(app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler))
        worker = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.payload = dict(source="demo", hour=20, capital=5000, fee="0.05", slip="0.05")

    def post(self, payload=None, expected=200, **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            conn.request("POST", "/compare", json.dumps(self.payload if payload is None else payload),
                         headers={"Content-Type": "application/json", "X-Session": app.TOKEN, **headers})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, expected, body)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return json.loads(body)
        finally:
            conn.close()

    def test_demo_one_load_no_journal_and_no_network(self):
        with patch.object(market, "demo", wraps=market.demo) as load, \
             patch.object(market, "public") as network, patch.object(app.journal, "save") as save:
            report = self.post()
        load.assert_called_once_with(20, 60)
        network.assert_not_called()
        save.assert_not_called()
        self.assertEqual(report["source"], "demo")
        self.assertEqual(report["eligible"], 30)
        self.assertEqual(len(report["rows"]), 4)
        self.assertEqual(report["capital"], 5000)

    def test_gmo_history_called_once_and_uses_explicit_dates(self):
        bars = market.demo(20, 60)
        days = [date(2025, 1, i) for i in range(1, 8)]
        payload = dict(self.payload, source="gmo", days=7, end="2025-01-07")
        with patch.object(market, "history", return_value=(bars, days)) as load:
            report = self.post(payload)
        load.assert_called_once_with(7, date(2025, 1, 7), hour=20, warmup=60)
        self.assertEqual((report["source"], report["candidates"], report["eligible"]), ("gmo", 7, 7))
        self.assertEqual(report["end"], "2025-01-07")

    def test_csv_input_and_incomplete_report(self):
        def csv(rows):
            return "time,open,high,low,close,volume\n" + "".join(
                f"{b.time},{b.open},{b.high},{b.low},{b.close},{b.volume}\n" for b in rows)
        bars = market.demo(20, 60)
        self.assertEqual(self.post(dict(self.payload, source="csv", csv=csv(bars[:84])))["eligible"], 1)
        error = self.post(dict(self.payload, source="csv", csv=csv(bars[1:84])), 400)
        self.assertIn("pemanasan", error["error"])

    def test_denied_body_consumed_without_parsing(self):
        from email.message import Message
        from io import BytesIO
        from unittest.mock import Mock
        h = object.__new__(app.Handler)
        h.server = Mock(server_port=8765)
        h.headers = Message()
        h.headers["Host"] = "example.org"
        h.headers["Content-Length"] = "7"
        h.rfile = BytesIO(b"invalid")
        h.connection = Mock()
        h.connection.gettimeout.return_value = None
        h.reply = Mock()
        with patch.object(app.json, "loads", side_effect=AssertionError("unauthorized body")):
            h.do_POST()
        self.assertEqual(h.rfile.tell(), 7)
        self.assertEqual(h.reply.call_args.kwargs["code"], 403)
        h.connection.settimeout.assert_called_with(None)
        h.headers.replace_header("Content-Length", "65537")
        h.rfile.seek(0)
        h.do_POST()
        self.assertEqual(h.rfile.tell(), 0)

    def test_repeated_forbidden_posts(self):
        for _ in range(15):
            self.post(expected=403, **{"X-Session": ""})
            self.post(expected=403, Host="example.org")

    def test_guard_and_invalid_inputs(self):
        self.post(expected=403, **{"X-Session": ""})
        self.post(expected=403, Host="example.org")
        for overrides in ({"hour": 23}, {"capital": 5001}, {"fee": -1}, {"source": "other"}):
            self.post(dict(self.payload, **overrides), 400)

    def test_compares_defaults_not_selected_strategy(self):
        report = self.post(dict(self.payload, strategy="ema_crossover", params={"fast": 2, "slow": 3}))
        ema = next(row for row in report["rows"] if row["strategy"] == "ema_crossover")
        self.assertEqual(ema["params"], {"fast": 5, "slow": 10})
