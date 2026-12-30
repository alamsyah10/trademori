from datetime import datetime, date
from threading import Thread, Barrier
from unittest import TestCase
from unittest.mock import patch
from trademori import market
from trademori.feed import FeedError


class CacheTests(TestCase):
    def setUp(self):
        market._archive.cache_clear()
        self.addCleanup(market._archive.cache_clear)
        self.enterContext(patch.object(market, "_recent", None))
        self.clock = self.enterContext(patch.object(market, "now", return_value=datetime(2026, 1, 2, 6, 0)))
        self.read = self.enterContext(patch.object(market, "day_bars", return_value=["bar"]))

    def test_exchange_rollover_and_current_ttl(self):
        day = date(2026, 1, 1)
        with patch.object(market, "monotonic", side_effect=[100, 101, 103, 104]):
            self.assertEqual(market.cached_day(day), ("bar",))
            market.cached_day(day)
            self.assertEqual(self.read.call_count, 1)
            market.cached_day(day)
            self.assertEqual(self.read.call_count, 2)
        self.clock.return_value = datetime(2026, 1, 2, 6, 1)
        market.cached_day(day)
        market.cached_day(day)
        self.assertEqual(self.read.call_count, 3)

    def test_concurrent_history_requests_share_one_read(self):
        day = date(2025, 12, 31)
        gate = Barrier(3)
        values = []
        def run():
            gate.wait()
            values.append(market.archive(day))
        threads = [Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        gate.wait()
        for thread in threads:
            thread.join(2)
        self.assertEqual(values, [("bar",), ("bar",)])
        self.read.assert_called_once_with(day)

    def test_failure_not_cached(self):
        self.read.side_effect = [FeedError("failed"), ["bar"]]
        with self.assertRaises(FeedError):
            market.archive(date(2025, 12, 31))
        self.assertEqual(market.archive(date(2025, 12, 31)), ("bar",))
