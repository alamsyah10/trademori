from datetime import datetime, timedelta
from decimal import Decimal as D
import unittest
from unittest.mock import patch

import app
from trademori import market
from trademori.feed import FeedError
from trademori.model import Bar, Settings, STEP
from trademori.paper import Session
from trademori.strategy import select


class SimulationTests(unittest.TestCase):
    def test_previous_demo_is_unchanged(self):
        result = app.history(dict(hour=20, capital=5000, fee="0.05", slip="0.05", source="demo"))
        self.assertEqual(len(result["trades"]), 14)
        self.assertEqual(result["balance"], D("4916.2289377825593600"))
        self.assertEqual(result["stress"], D("-104.3121741199417600"))

    def test_paper_across_exchange_boundary(self):
        start = datetime(2026, 1, 2, 6)
        rule = select(dict(strategy="ema_crossover"))
        session = Session(Settings(), start - timedelta(seconds=1), rule)
        bars = [Bar.parse(start + i*STEP, [10_000_000 if i < 0 else 10_010_000]*4 + [1])
                for i in range(-60, 1)]
        now = start + STEP + timedelta(seconds=5)
        session.last = now - timedelta(seconds=10)
        with patch.object(market, "now", return_value=now), \
             patch.object(market, "day_bars", side_effect=[bars[:-1], bars[-1:]]) as read, \
             patch.object(market, "quotes", return_value=(D(10010000), D(10000000), now)):
            self.assertIsNotNone(session.tick()["position"])
        self.assertEqual([c.args[0] for c in read.call_args_list],
                         [start.date() - timedelta(days=1), start.date()])

    def test_missing_warmup_blocks_entry(self):
        start = datetime(2026, 1, 2, 20)
        session = Session(Settings(), start - timedelta(seconds=1), select(dict(strategy="bollinger_bands")))
        now = start + STEP + timedelta(seconds=5)
        session.last = now
        with patch.object(market, "now", return_value=now), patch.object(market, "day_bars", return_value=[]), \
             patch.object(market, "quotes") as quote, self.assertRaisesRegex(FeedError, "pemanasan"):
            session.tick()
        quote.assert_not_called()
        self.assertIsNone(session.pos)
