import unittest
from trademori import strategy, market


class MonitorTests(unittest.TestCase):
    def test_signal_parity(self):
        for name in strategy.REGISTRY:
            rule = strategy.select({"strategy": name})
            bars = market.demo(20, rule.warmup)
            for i in range(1, 19):
                window = bars[:rule.warmup+i]
                detail, signal = strategy.explain(rule, window)
                self.assertTrue(detail)
                self.assertEqual(signal, rule.triggered(window[:rule.warmup], window[rule.warmup:]))
                if rule.warmup or i > 3:
                    self.assertEqual("×" not in detail, signal)
