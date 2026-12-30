from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from trademori import analytics
from trademori.execution import Position
from trademori.model import Settings
from trademori.paper import Session
from trademori.storage import Journal

NOW = datetime(2026, 12, 29, 23, 59)


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.journal = Journal(Path(folder) / "test.db")
        self.journal.initialize(NOW)

    def record(self, status="completed", net=None, at=NOW):
        session = Session(Settings(fee=D(0), slip=D(0)), at)
        if net is not None or status in ("running", "unresolved"):
            session.pos = Position(at, D(1), D(10), D(9), D(11), D(1))
            session.note(at, "entry", "entry")
        if status != "running":
            bid = D(10) + D(net) if net is not None else None
            session.finish(at + timedelta(minutes=10), "manual", bid, status=status)
        self.journal.save(session)
        return session.journal_id

    def test_empty_and_read_only(self):
        with self.journal.snapshot() as db:
            page = analytics.sessions(db)
            self.assertEqual((page["pages"], page["items"]), (1, []))
            self.assertIsNone(analytics.detail(db, "missing"))
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM sessions")

    def test_missing_is_not_breakeven(self):
        for state in analytics.STATUSES:
            self.record(state)
        with self.journal.snapshot() as db:
            stats = analytics.sessions(db)["stats"]
        self.assertEqual((stats["total"], stats["unresolved"], stats["closed"]), (5, 1, 0))
        self.assertIsNone(stats["win_rate"])
        self.assertIsNone(stats["net_pnl"])
        self.assertEqual(stats["curve"], [])

    def test_realized_only_in_exit_order(self):
        self.record("stopped", "-0.1")
        self.record(net="0.3", at=NOW - timedelta(hours=1))
        self.record(net="0", at=NOW + timedelta(hours=1))
        self.record(net="0.2", at=NOW + timedelta(hours=2))
        self.record("interrupted")
        with self.journal.snapshot() as db:
            stats = analytics.sessions(db)["stats"]
        self.assertEqual((stats["closed"], stats["flat"], stats["win_rate"]), (4, 1, "50"))
        self.assertEqual((stats["avg_win"], stats["avg_loss"]), ("0.25", "-0.1"))
        self.assertEqual((stats["profit_factor"], stats["net_pnl"]), ("5", "0.4"))
        self.assertEqual([p["pnl"] for p in stats["curve"]], ["0.3", "0.2", "0.2", "0.4"])

    def test_filters_by_creation_date_and_details(self):
        sid = self.record("stopped", "1.000000000000001")
        self.record()
        self.record("stopped", at=NOW + timedelta(minutes=2))
        with self.journal.snapshot() as db:
            data = analytics.sessions(db, start="2026-12-29", end="2026-12-29", status="stopped")
            row = analytics.detail(db, sid)
        self.assertEqual([r["id"] for r in data["items"]], [sid])
        self.assertIsNone(data["stats"]["profit_factor"])
        self.assertEqual(data["stats"]["net_pnl"], "1.000000000000001")
        self.assertEqual(row["strategy_config"]["risk"], "0.005")
        self.assertEqual(row["trade"]["status"], "closed")
        self.assertEqual([e["sequence"] for e in row["events"]], [1, 2, 3])

    def test_pagination_does_not_change_statistics(self):
        first = self.record(net="-1")
        for _ in range(analytics.PAGE_SIZE):
            self.record()
        with self.journal.snapshot() as db:
            a, b = (analytics.sessions(db, page=n) for n in (1, 2))
        self.assertEqual(a["stats"], b["stats"])
        self.assertEqual(a["stats"]["profit_factor"], "0")
        self.assertEqual([r["id"] for r in b["items"]], [first])
        self.assertNotIn(first, [r["id"] for r in a["items"]])

    def test_invalid_filters(self):
        for args in ({"start": "2026-02-29"}, {"end": "20261201"}, {"status": "open"},
                     {"start": "2026-12-29", "end": "2026-12-28"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                analytics.filters(**args)
