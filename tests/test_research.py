from datetime import date
import sqlite3
import unittest
from unittest.mock import patch
from trademori import research as r, market


class ResearchTests(unittest.TestCase):
    def test_no_holdout_leak(self):
        bars = market.demo(20, 60)
        days = sorted({b.time.date() for b in bars})
        first = r.evaluate(bars, days, 20, r.Settings(), 10, 10)
        changed = r.evaluate(bars[:84*11], days, 20, r.Settings(), 10, 10)
        self.assertEqual(len(first["folds"]), 2)
        for k in ("selected", "training"):
            self.assertEqual(first["folds"][0][k], changed["folds"][0][k])
        self.assertTrue(changed["folds"][1]["skipped"])

    def test_resumable(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        r.init(db)
        d = date(2025, 1, 1)
        with patch.object(market, "archive", return_value=market.demo(20)[:24]) as load:
            r.download(db, d, d)
            r.download(db, d, d)
            load.assert_called_once()

    def test_deterministic_bootstrap(self):
        rows = [{"net": r.D(1)}, {"net": r.D(-2)}]
        self.assertEqual(r.bootstrap(rows, 5000), r.bootstrap(rows, 5000))
        self.assertIsNone(r.bootstrap([], 5000))
