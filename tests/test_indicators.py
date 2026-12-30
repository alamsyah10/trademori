from datetime import date, datetime, timedelta
from decimal import Decimal as D
import unittest
from unittest.mock import patch

from trademori import indicators, market
from trademori.model import STEP


class IndicatorTests(unittest.TestCase):
    def test_ema_seeds_with_mean(self):
        self.assertEqual(indicators.ema(list(map(D, [1, 2, 3, 6])), 3), 4)

    def test_wilder_smoothing_and_edges(self):
        for prices, expected in (([1, 2, 3], 100), ([4, 3, 2], 0), ([1, 1, 1], 50),
                                 ([10, 12, 10, 13], 80)):
            self.assertEqual(indicators.rsi(list(map(D, prices)), 2), expected)

    def test_population_band(self):
        self.assertEqual(indicators.lower_band(list(map(D, [99, 2, 4])), 2, D("1.5")), D("1.5"))

    def test_short_input(self):
        for fn, args in ((indicators.ema, ()), (indicators.rsi, ()), (indicators.lower_band, (2,))):
            with self.assertRaises(ValueError):
                fn([D(5)], 3, *args)

    def test_demo_session_prices_unchanged(self):
        original = market.demo(6)
        bars = market.demo(6, 60)
        self.assertEqual([b for b in bars if b.time.hour >= 6], original)
        book = {b.time: b for b in bars}
        prior = market.closed_window(book, original[0].time - 60 * STEP, 60)
        self.assertEqual(prior[-1].close, original[0].open)
        del book[prior[3].time]
        self.assertIsNone(market.closed_window(book, prior[0].time, 60))

    @patch.object(market, "now", return_value=datetime(2026, 1, 20))
    @patch.object(market, "archive", return_value=[])
    def test_history_fetches_only_required_exchange_days(self, archive, clock):
        for hour, count in ((6, 8), (10, 8), (11, 7), (20, 7)):
            archive.reset_mock()
            _, dates = market.history(7, date(2026, 1, 15), hour=hour, warmup=60)
            self.assertEqual(len(dates), 7)
            self.assertEqual(archive.call_count, count)
            if count == 8:
                archive.assert_any_call(dates[0] - timedelta(days=1))
