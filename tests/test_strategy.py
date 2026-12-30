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
