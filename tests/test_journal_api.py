"""Offline HTTP tests against a real, ephemeral loopback server."""
import csv
from datetime import datetime
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import app
from trademori.model import Settings
from trademori.paper import Session
from trademori.storage import Journal


class JournalApiTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.journal = Journal(Path(folder) / "journal.db")
        self.at = datetime(2026, 12, 30)
        self.journal.initialize(self.at)
        self.enterContext(patch.object(app, "journal", self.journal))
        self.server = self.enterContext(app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler))
        worker = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def get(self, path="", expected=200, **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            conn.request("GET", "/api/sessions" + path, headers={"X-Session": app.TOKEN, **headers})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, expected, body)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            if response.getheader("Content-Type").startswith("text/csv"):
                return list(csv.DictReader(StringIO(body.decode("utf-8-sig"))))
            return json.loads(body)
        finally:
            conn.close()

    def test_risk_control(self):
        for path, token, status in [("/halt", "", 403), ("/risk", app.TOKEN, 200),
                                    ("/halt", app.TOKEN, 200)]:
            conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
            try:
                conn.request("POST", path, "{}", headers={"X-Session": token})
                response = conn.getresponse()
                data = json.loads(response.read())
                self.assertEqual(response.status, status)
                if status == 200:
                    self.assertEqual("Halt manual" in data["reasons"], path == "/halt")
            finally:
                conn.close()
        self.assertTrue(self.journal.halted())

    def test_same_host_and_token_required(self):
        self.get(expected=403, Host="example.org")
        for path in ("", ".csv", "/" + "a" * 32):
            self.get(path, 403, **{"X-Session": ""})

    def test_invalid_requests(self):
        for path in ("?page=0", "?page=2&page=1", "?status=unknown", "?other=a",
                     "?start=2026-11-31", ".csv?page=2", "?end=2026-01-02&start=2026-03-04"):
            self.get(path, 400)
        self.get("/invalid", 404)
        self.get("/" + "0" * 32, 404)

    def test_list_and_details_never_interrupt_worker(self):
        session = Session(Settings(), self.at)
        self.journal.save(session)
        row, = self.get("?status=running")["items"]
        self.assertEqual(row["id"], session.journal_id)
        detail = self.get("/" + row["id"])
        self.assertEqual(detail["events"][0]["event_type"], "start")
        self.assertIsNone(detail["trade"])
        self.assertEqual(self.journal.recent()[0]["status"], "running")

    def test_csv_includes_all_filtered_pages_and_quotes_text(self):
        for i in range(21):
            session = Session(Settings(), self.at)
            session.finish(self.at, 'Baris, "satu"\nlanjut' if i else "=1+1", status="stopped")
            self.journal.save(session)
        self.journal.save(Session(Settings(), self.at))
        page = self.get("?page=2&status=stopped")
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["stats"]["total"], 21)
        rows = self.get(".csv?status=stopped")
        self.assertEqual(len(rows), 21)
        self.assertEqual(rows[0]["net_pnl"], "")
        self.assertEqual(rows[0]["end_reason"], 'Baris, "satu"\nlanjut')
        self.assertEqual(rows[-1]["end_reason"], "'=1+1")

    def test_missing_database_does_not_create_one(self):
        self.journal.path.unlink()
        with self.assertLogs(level="ERROR"):
            self.get(expected=503)
        self.assertFalse(self.journal.path.exists())

    def test_strategy_filter_applies_to_page_stats_csv_and_cli(self):
        with patch.multiple(app, paper=None, owner=None), patch.object(app.market, "now", return_value=self.at):
            for name in ("opening_range_breakout", "ema_crossover"):
                item = app.control("/start", dict(strategy=name, capital=5000, fee="0.05", slip="0.05",
                                                  params={"fast": 4} if name == "ema_crossover" else {}))
                app.control("/stop", item)
        query = "?strategy=ema_crossover&start=2026-12-30&end=2026-12-30&status=stopped"
        page = self.get(query + "&page=1")
        self.assertEqual(page["stats"]["total"], 1)
        row, = page["items"]
        self.assertEqual(row["strategy_name"], "ema_crossover")
        detail = self.get("/" + row["id"])
        self.assertEqual(detail["strategy_config"]["params"], {"fast": 4, "slow": 10})
        self.assertEqual(detail["strategy_config"]["warmup"], 60)
        exported, = self.get(".csv" + query)
        self.assertEqual(json.loads(exported["strategy_config"]), detail["strategy_config"])
        self.assertEqual(self.journal.recent()[0]["strategy_name"], "ema_crossover")
        self.get("?strategy=invalid", 400)
        self.get(".csv?strategy=invalid", 400)

    def test_v03_database_needs_no_migration(self):
        session = Session(Settings(), self.at)
        session.finish(self.at, "manual", status="stopped")
        self.journal.save(session)
        with self.journal._connect() as db:
            db.execute("UPDATE sessions SET strategy_config = ?", (json.dumps({
                "capital": "5000", "step": "0.00001", "fee": "0.0005", "slip": "0.0005",
                "risk": "0.005", "stop": "0.008", "target": "0.016"
            }),))
        self.journal.initialize(self.at)
        legacy, = self.get("?strategy=opening_range_breakout")["items"]
        self.assertEqual(legacy["id"], session.journal_id)
        self.assertNotIn("params", self.get("/" + legacy["id"])["strategy_config"])
        self.assertEqual(self.get("?strategy=ema_crossover")["stats"]["total"], 0)
