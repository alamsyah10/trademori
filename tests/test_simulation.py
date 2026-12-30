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

    def test_same_first_signal_in_paper_and_history(self):
        # Feed the entire day to paper, including future candles it must ignore.
        rows = market.demo(20, 60)
        for item in app.catalog():
            rule = select({"strategy": item["name"]})
            result = app.backtest.simulate(rows, 20, Settings(), strategy=rule)
            expected = result["trades"][0]
            start = datetime.fromisoformat(expected["day"] + "T20:00")
            session = Session(Settings(), start - timedelta(seconds=1), rule)
            with self.subTest(rule=rule.name), patch.object(market, "day_bars", return_value=rows), \
                 patch.object(market, "now") as clock, patch.object(market, "quotes") as quote:
                for i in range(1, 19):
                    stamp = start + STEP*i + timedelta(seconds=5)
                    clock.return_value = stamp
                    session.last = stamp - timedelta(seconds=10)
                    quote.return_value = D(10010000), D(10000000), stamp
                    session.tick()
                    if session.pos:
                        break
                self.assertIsNotNone(session.pos)
                self.assertEqual(session.pos.time.strftime("%H:%M"), expected["entered"])

    def test_signal_cannot_see_future_prices(self):
        start = datetime(2026, 1, 1, 20)
        rule = select({"strategy": "ema_crossover"})
        for later in (8_000_000, 12_000_000):
            bars = []
            for i in range(-60, 24):
                price = 10_000_000 if i < 0 else (10_010_000 if i == 0 else later)
                opened = 10_020_000 if i == 1 else price
                bars.append(Bar.parse(start + STEP*i,
                                      [opened, max(price, opened), min(price, opened), price, 1]))
            trade, = app.backtest.simulate(bars, 20, Settings(), strategy=rule)["trades"]
            self.assertEqual(trade["entered"], "20:05")
            self.assertEqual(trade["entry"], D(10020000)*D("1.0005"))

    def test_csv_requires_complete_warmup_and_excludes_skipped_day(self):
        bars = market.demo(20, 60)
        def as_csv(rows):
            return "time,open,high,low,close,volume\n" + "".join(
                f"{b.time},{b.open},{b.high},{b.low},{b.close},{b.volume}\n" for b in rows)
        cfg = dict(source="csv", capital=5000, fee="0.05", slip="0.05", hour=20, strategy="rsi_reversion")
        with self.assertRaisesRegex(ValueError, "60 candle"):
            app.history(dict(cfg, csv=as_csv(bars[1:84])))
        result = app.history(dict(cfg, csv=as_csv(bars[1:168])))
        self.assertEqual((result["skipped"], result["missing_warmup"]), (1, 1))
        self.assertEqual(result["curve"][0]["balance"], D(5000))
        self.assertEqual(result["strategy"], "rsi_reversion")

    def test_stress_preserves_custom_settings(self):
        cfg = dict(source="demo", hour=20, capital=5000, fee="0.05", slip="0.05",
                   strategy="ema_crossover", params={"fast": 3, "slow": 9})
        result = app.history(cfg)
        stress = app.backtest.simulate(market.demo(20, 60), 20, Settings(slip=D("0.001")),
                                       strategy=select(cfg))
        self.assertEqual(result["params"], cfg["params"])
        self.assertEqual(result["stress"], stress["balance"] - D(5000))

    def test_rejected_strategy_does_not_start_or_write(self):
        with patch.multiple(app, paper=None, owner=None), patch.object(app.journal, "save") as save:
            with self.assertRaises(ValueError):
                app.control("/start", dict(capital=5000, fee=0, slip=0,
                                           strategy="ema_crossover", params={"slow": 4}))
            save.assert_not_called()
            self.assertIsNone(app.paper)
