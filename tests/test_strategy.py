from datetime import datetime
import unittest

from trademori.model import Bar, STEP
from trademori.strategy import DEFAULT, catalog, select


def candles(prices):
    start = datetime(2026, 1, 1, 10)
    return [Bar.parse(start + i * STEP, (p, p, p, p, 1)) for i, p in enumerate(prices)]


class StrategyTests(unittest.TestCase):
    def test_breakout_is_the_legacy_default(self):
        self.assertEqual(select({}).describe(), dict(strategy=DEFAULT, params={}, warmup=0))
        self.assertEqual(catalog()[0]["name"], DEFAULT)
        self.assertFalse(select({}).triggered([], candles([10, 11, 12])))

    def test_invalid_selection(self):
        for data in ({"strategy": "unknown"}, {"strategy": []}, {"params": None},
                     {"params": {"slow": 1}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                select(data)

    def test_ema_cross_is_an_edge_not_a_trend(self):
        rule = select({"strategy": "ema_crossover"})
        bars = candles([100] * 60 + [101, 102])
        self.assertTrue(rule.triggered(bars[:60], bars[60:61]))
        self.assertFalse(rule.triggered(bars[:60], bars[60:]))
        self.assertFalse(rule.triggered(bars[:59], bars[60:61]))

    def test_rsi_must_recover(self):
        rule = select({"strategy": "rsi_reversion"})
        bars = candles(list(range(100, 40, -1)) + [40, 60])
        self.assertFalse(rule.triggered(bars[:60], bars[60:61]))
        self.assertTrue(rule.triggered(bars[:60], bars[60:]))

    def test_bollinger_must_reenter(self):
        rule = select({"strategy": "bollinger_bands", "params": {"deviation": "2.5"}})
        bars = candles([100] * 60 + [80, 100])
        self.assertFalse(rule.triggered(bars[:60], bars[60:61]))
        self.assertTrue(rule.triggered(bars[:60], bars[60:]))
        self.assertEqual(str(rule.params["deviation"]), "2.5")

    def test_flat_and_expired_signals(self):
        for spec in catalog():
            rule = select({"strategy": spec["name"]})
            prior = candles([100] * rule.warmup)
            for values in ([], [100], [100] * 18 + [110]):
                self.assertFalse(rule.triggered(prior, candles(values)))

    def test_reject_invalid_settings(self):
        for name, params in (("ema_crossover", {"fast": 10}), ("ema_crossover", {"fast": True}),
                             ("rsi_reversion", {"threshold": "NaN"}), ("rsi_reversion", {"period": 3.5}),
                             ("bollinger_bands", {"deviation": "2.01"}),
                             ("bollinger_bands", {"period": 5, "deviation": 2})):
            with self.subTest(params=params), self.assertRaises(ValueError):
                select(dict(strategy=name, params=params))
