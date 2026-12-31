from datetime import date
from decimal import Decimal as D
import unittest

from trademori import backtest, comparison, market
from trademori.model import Settings


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.bars = market.demo(20, 60)
        self.cfg = Settings()

    def test_same_sample_and_defaults_as_individual_backtests(self):
        r = comparison.compare(self.bars, 20, self.cfg)
        self.assertEqual((r["candidates"], r["eligible"], r["early_days"], r["late_days"]),
                         (30, 30, 15, 15))
        self.assertEqual(r["early_end"], "2025-01-15")
        for rule, row in zip(comparison.default_strategies(), r["rows"], strict=True):
            original = backtest.simulate(self.bars, 20, self.cfg, strategy=rule)
            self.assertEqual(row["strategy"], rule.name)
            self.assertEqual(row["params"], rule.params)
            self.assertEqual(row["net_pnl"], original["balance"]-self.cfg.capital)
            self.assertEqual(row["trades"], len(original["trades"]))
            self.assertEqual(row["trades"]+row["no_signal"]+row["rejected"], 30)
            self.assertEqual(row["wins"]+row["losses"]+row["flat"], row["trades"])

    def test_exclude_incomplete_warmup_and_session_for_every_strategy(self):
        # Drop first warmup candle on day one, one session candle on day two.
        bars = self.bars[1:167] + self.bars[168:]
        days = [date(2025, 1, i) for i in range(1, 31)]
        r = comparison.compare(bars, 20, self.cfg, days)
        self.assertEqual(r["excluded"], [
            {"day": "2025-01-01", "reason": "warmup"},
            {"day": "2025-01-02", "reason": "session"}])
        self.assertEqual((r["eligible"], r["early_days"], r["late_days"]), (28, 13, 15))
        eligible = [date.fromisoformat(d) for d in r["eligible_dates"]]
        for rule, row in zip(comparison.default_strategies(), r["rows"], strict=True):
            expected = backtest.simulate(bars, 20, self.cfg, eligible, strategy=rule)
            self.assertEqual(row["net_pnl"], expected["balance"]-self.cfg.capital)
            self.assertEqual(row["trades"]+row["no_signal"]+row["rejected"], 28)

    def test_halves_restart_at_initial_capital_and_stress_resizes(self):
        from dataclasses import replace
        r = comparison.compare(self.bars, 20, self.cfg)
        rule = comparison.default_strategies()[0]
        dates = [date.fromisoformat(d) for d in r["eligible_dates"]]
        for k, days in (("early", dates[:15]), ("late", dates[15:])):
            expected = backtest.simulate(self.bars, 20, self.cfg, days, strategy=rule)
            self.assertEqual(r["rows"][0][k], comparison.metrics(expected))
        stress = backtest.simulate(self.bars, 20, replace(self.cfg, slip=self.cfg.slip*2),
                                   strategy=rule)
        self.assertEqual(r["rows"][0]["stress_net"], stress["balance"]-self.cfg.capital)

    def test_single_day_does_not_invent_earlier_results(self):
        r = comparison.compare(self.bars[:84], 20, self.cfg)
        self.assertEqual((r["early_days"], r["late_days"]), (0, 1))
        self.assertIsNone(r["early_end"])
        self.assertTrue(all(row["early"] is None for row in r["rows"]))

    def test_missing_zero_volume_and_duplicate_data(self):
        from dataclasses import replace
        for bars in (self.bars[1:84], [replace(self.bars[0], volume=D(0)), *self.bars[1:84]]):
            with self.assertRaisesRegex(ValueError, "60 candle pemanasan"):
                comparison.compare(bars, 20, self.cfg)
        with self.assertRaisesRegex(ValueError, "sama dua kali"):
            comparison.compare([*self.bars, self.bars[0]], 20, self.cfg)

    def test_metrics_edge_cases(self):
        def sample(pnls):
            return comparison.metrics(dict(
                trades=[{"net": D(n)} for n in pnls], wins=sum(n>0 for n in pnls),
                balance=D(5000+sum(pnls)), start=D(5000), drawdown=D(0), fees=D(0),
                curve=[{"reason":"Target"} for _ in pnls], skipped=0))
        empty = sample([])
        self.assertIsNone(empty["win_rate"])
        self.assertIsNone(empty["profit_factor"])
        self.assertIsNone(empty["expectancy"])
        self.assertIsNone(sample([10, 0])["profit_factor"])
        self.assertEqual(sample([-5])["profit_factor"], D(0))
        mixed = sample([12, -4, 0])
        self.assertEqual(mixed["profit_factor"], D(3))
        self.assertEqual(mixed["flat"], 1)
        self.assertAlmostEqual(mixed["expectancy"], D(8)/3)
