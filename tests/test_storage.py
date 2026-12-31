"""Exercise the journal with temporary databases and offline market fixtures."""
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import app
from trademori import market
from trademori.feed import FeedError
from trademori.model import Bar, STEP
from trademori.storage import Journal


T = datetime(2026, 12, 29, 23, 39, 59)
CFG = dict(capital="4999.999999999999", fee="0.05", slip="0.05")


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data #1" / "trademori.db"
        self.journal = Journal(self.path)
        self.journal.initialize(T)
        self.enterContext(patch.multiple(app, paper=None, owner=None, journal=self.journal))
        self.clock = self.enterContext(patch.object(market, "now", return_value=T))
        self.quote = self.enterContext(patch.object(market, "quotes"))
        self.candles = self.enterContext(patch.object(market, "day_bars"))

    def records(self, table):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]

    def events(self):
        return [row["event_type"] for row in self.records("session_events")]

    def start(self):
        return app.control("/start", CFG)

    def open_position(self):
        result = self.start()
        start = T + timedelta(seconds=1)
        self.candles.return_value = [
            Bar.parse(start + STEP*i, (10000000, 10000100, 9999900, 10000000, 10))
            for i in range(3)
        ] + [Bar.parse(start + STEP*3, (10000000, 10000300, 10000000, 10000200, 20))]
        for seconds in range(0, 1211, 10):
            at = start + timedelta(seconds=seconds)
            self.clock.return_value = at
            self.quote.return_value = (D("10010000.0123456789"), D(10000000), at)
            app.worker_step()
        self.assertIsNotNone(app.paper.pos)
        return result

    def test_start_stop_and_reopen_without_duplicates(self):
        r = self.start()
        self.assertNotEqual(r["id"], self.journal.recent()[0]["id"])
        app.control("/tick", r)
        app.control("/current", {})
        app.control("/stop", r)
        app.control("/stop", r)
        self.journal.initialize(T)
        row, = self.records("sessions")
        self.assertEqual(row["status"], "stopped")
        self.assertEqual(row["initial_balance"], CFG["capital"])
        self.assertEqual(json.loads(row["strategy_config"])["fee"], "0.0005")
        self.assertEqual(row["final_balance"], row["initial_balance"])
        self.assertEqual(self.events(), ["start", "stopped"])
        self.assertEqual(self.records("trades"), [])
        self.start()
        self.assertEqual([s["status"] for s in self.journal.recent()], ["running", "stopped"])

    def test_entry_exit_cross_midnight_and_precision(self):
        self.open_position()
        pos = app.paper.pos
        row, = self.records("trades")
        self.assertEqual(row["status"], "open")
        self.assertEqual(row["entry_price"], str(pos.entry))
        self.assertEqual(row["quantity"], str(pos.units))
        self.assertEqual(row["entry_at"], "2026-12-30T00:00:10+09:00")
        self.clock.return_value += timedelta(seconds=10)
        self.quote.return_value = (D(11000001), D(11000000), self.clock.return_value)
        worker = Thread(target=app.worker_step)
        worker.start()
        worker.join()
        app.worker_step()
        row, = self.records("trades")
        self.assertEqual(row["status"], "closed")
        self.assertEqual(row["exit_reason"], "Target")
        self.assertEqual(row["net_pnl"], str(app.paper.trade["net"]))
        self.assertEqual(row["fees"], str(app.paper.trade["fees"]))
        self.assertEqual(self.events(), ["start", "decision", "decision", "decision", "decision", "entry", "exit"])
        first, = self.journal.recent()
        self.assertEqual(first["status"], "completed")
        self.assertEqual(D(first["final_balance"]), D(CFG["capital"]) + D(row["net_pnl"]))

    def test_manual_exit_records_realized_result_once(self):
        r = self.open_position()
        result = app.control("/stop", r)
        app.control("/stop", r)
        row, = self.journal.recent()
        self.assertEqual(row["status"], "stopped")
        self.assertEqual(row["trade_status"], "closed")
        self.assertEqual(row["net_pnl"], str(result["trade"]["net"]))
        self.assertEqual(self.events().count("exit"), 1)

    def test_disk_failure_before_entry_stops_further_ticks(self):
        self.start()
        self.quote.side_effect = FeedError("Timeout")
        with patch.object(self.journal, "save", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertLogs(level="ERROR"):
                app.worker_step()
            self.assertFalse(app.paper.active)
            with self.assertLogs(level="ERROR"), self.assertRaises(ValueError):
                self.start()
        app.worker_step()
        self.assertEqual(self.quote.call_count, 1)
        self.assertEqual(self.journal.recent()[0]["status"], "interrupted")
        self.assertIsNone(self.journal.recent()[0]["final_balance"])

    def test_connection_recovery_and_no_duplicate_events(self):
        self.start()
        self.quote.side_effect = FeedError("Timeout")
        app.worker_step()
        app.worker_step()
        self.quote.side_effect = None
        self.quote.return_value = (D(100), D(99), T)
        app.worker_step()
        self.assertEqual(self.events(), ["start", "feed_error", "recovered"])

    def test_open_trade_feed_failure(self):
        self.open_position()
        self.quote.side_effect = FeedError("Timeout")
        app.worker_step()
        self.assert_unresolved()
        with self.assertRaises(ValueError):
            self.start()

    def assert_unresolved(self):
        trade, = self.records("trades")
        self.assertEqual(trade["status"], "unresolved")
        for col in ("exit_at", "exit_price", "fees", "net_pnl", "exit_reason"):
            self.assertIsNone(trade[col])
        row, = self.journal.recent()
        self.assertEqual(row["status"], "unresolved")
        self.assertIsNone(row["final_balance"])

    def test_restart_with_position(self):
        self.open_position()
        reopened = Journal(self.path)
        reopened.initialize(T + timedelta(hours=1))
        reopened.initialize(T + timedelta(hours=2))
        self.assert_unresolved()
        self.assertIsNone(self.records("sessions")[0]["ended_at"])
        self.assertEqual(self.events().count("restart"), 1)

    def test_read_only_history_and_restart_without_entry(self):
        self.start()
        reader = Journal(self.path)
        self.assertEqual(reader.recent()[0]["status"], "running")
        reader.initialize(T + timedelta(minutes=1))
        self.assertEqual(reader.recent()[0]["status"], "interrupted")
        self.assertEqual(self.events(), ["start", "restart"])
        self.assertEqual(self.records("trades"), [])

    def test_newer_schema_is_rejected(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA user_version = 999")
        with self.assertRaisesRegex(RuntimeError, "999"):
            self.journal.initialize(T)

    def test_failed_event_insert_rolls_back_session(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON session_events
                          BEGIN SELECT RAISE(ABORT, 'test'); END""")
        with self.assertLogs(level="ERROR"), self.assertRaisesRegex(ValueError, "SQLite"):
            self.start()
        self.assertIsNone(app.paper)
        self.assertEqual(self.records("sessions"), [])

    def test_failed_save_stops_and_retries_without_fake_fill(self):
        self.open_position()
        self.quote.side_effect = FeedError("Timeout")
        with patch.object(self.journal, "save", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertLogs(level="ERROR"):
                app.worker_step()
        self.assertFalse(app.paper.active)
        self.assertEqual(self.journal.recent()[0]["trade_status"], "open")
        app.worker_step()
        self.assert_unresolved()
        self.assertEqual(self.events().count("feed_error"), 1)

    def test_synthetic_backtest_does_not_write_sessions(self):
        app.history(dict(CFG, source="demo", hour=20))
        self.assertEqual(self.journal.recent(), [])
