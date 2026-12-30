from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from threading import Event, Thread
from time import monotonic, sleep

import app
from trademori import market
from trademori.feed import FeedError
from trademori.model import Bar, STEP
from trademori.storage import Journal
from trademori.stream import OrderBookFeed
from test_stream import frame

START = datetime(2026, 1, 2, 20)
CFG = dict(capital="5000", fee="0.05", slip="0.05", strategy="ema_crossover")


class PaperStreamTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        journal = Journal(Path(folder)/"test.db")
        self.now = START-timedelta(seconds=1)
        self.timer = 100.0
        journal.initialize(self.now)
        self.enterContext(patch.multiple(app, paper=None, owner=None, journal=journal))
        self.enterContext(patch.object(market, "now", side_effect=lambda: self.now))
        self.rest_quotes = self.enterContext(patch.object(market, "quotes", side_effect=AssertionError("REST quote forbidden")))
        self.status = self.enterContext(patch.object(market, "status", return_value="OPEN"))
        self.bars = self.enterContext(patch.object(market, "cached_day", return_value=[
            Bar.parse(START+i*STEP, [10000000 if i < 0 else 10010000]*4+[1])
            for i in range(-60, 1)]))
        self.feed = OrderBookFeed(clock=lambda: self.now, timer=lambda: self.timer)
        self.result = app.control("/start", CFG)

    def advance(self, at, *, bid="10000000", ask="10010000"):
        self.timer += (at-self.now).total_seconds()
        self.now = at
        self.feed._accept(frame(at, ask, bid))

    def enter_position(self):
        self.advance(START)
        app.worker_step(self.feed)
        # Periodic ticks before entry; no candles or REST status yet.
        for i in range(1, 30):
            self.advance(START+timedelta(seconds=i*10))
            app.worker_step(self.feed)
        self.bars.assert_not_called()
        self.status.assert_not_called()
        self.advance(START+STEP+timedelta(seconds=5))
        app.worker_step(self.feed)
        self.assertIsNotNone(app.paper.pos)
        self.status.assert_called_once()
        self.bars.assert_called_once()
        self.rest_quotes.assert_not_called()

    def test_position_uses_websocket_only(self):
        self.enter_position()
        self.advance(self.now+timedelta(seconds=1), ask="11010000", bid="11000000")
        app.worker_step(self.feed)
        self.assertEqual(app.paper.trade["reason"], "Target")
        self.assertEqual(app.journal.recent()[0]["trade_status"], "closed")
        self.status.assert_called_once()
        self.rest_quotes.assert_not_called()
        self.bars.assert_called_once()

    def test_disconnected_open_position_is_unresolved(self):
        self.enter_position()
        self.feed._disconnect("network")
        app.worker_step(self.feed)
        self.assertEqual(app.journal.recent()[0]["trade_status"], "unresolved")
        self.assertIsNone(app.paper.trade)
        self.rest_quotes.assert_not_called()

    def test_fast_reconnect_within_worker_tick_is_unresolved(self):
        self.enter_position()
        self.feed._disconnect("network")
        self.advance(self.now+timedelta(seconds=1), ask="12010000", bid="12000000")
        app.worker_step(self.feed)
        self.assertEqual(app.journal.recent()[0]["trade_status"], "unresolved")
        self.assertIsNone(app.paper.trade)

    def test_manual_stop_rejects_gap_even_after_reconnect(self):
        self.enter_position()
        self.feed._disconnect("network")
        self.advance(self.now+timedelta(seconds=1))
        self.assertTrue(app.control("/stop", self.result)["unresolved"])
        self.assertIsNone(app.paper.trade)

    def test_manual_stop_uses_fresh_price(self):
        self.enter_position()
        self.advance(self.now+timedelta(seconds=1), ask="10110000", bid="10100000")
        r = app.control("/stop", self.result)
        self.assertEqual(r["trade"]["exit"], D("10100000")*(1-app.paper.cfg.slip))
        self.assertEqual(app.journal.recent()[0]["trade_status"], "closed")

    def test_pre_entry_recovers_without_rest_ticker(self):
        app.worker_step(self.feed)
        self.assertTrue(app.paper.active)
        self.assertIsNotNone(app.paper.failure)
        self.advance(START)
        app.worker_step(self.feed)
        self.assertIsNone(app.paper.failure)
        self.rest_quotes.assert_not_called()
        self.status.assert_not_called()

    def test_rate_limit_on_entry_does_not_create_position(self):
        self.advance(START)
        app.worker_step(self.feed)
        self.now = START+STEP
        app.paper.last = self.now
        self.advance(self.now+timedelta(seconds=5))
        self.status.side_effect = FeedError("ERR-5003")
        app.worker_step(self.feed)
        self.assertIsNone(app.paper.pos)
        self.assertEqual(app.paper.count, 0)
        self.assertTrue(app.paper.active)
        self.assertIn("ERR-5003", app.paper.failure)
        self.status.side_effect = None
        self.advance(self.now+timedelta(seconds=2))
        app.worker_step(self.feed)
        self.assertIsNotNone(app.paper.pos)
        self.assertIsNone(app.paper.failure)

    def test_final_feed_statistics_are_retained_and_journaled(self):
        self.advance(START)
        app.worker_step(self.feed)
        self.feed._disconnect("network")
        app.worker_step(self.feed)
        self.advance(START+timedelta(seconds=2))
        app.worker_step(self.feed)
        r = app.control("/stop", self.result)
        self.assertEqual(r["feed"]["failures"], 1)
        self.assertEqual(r["feed"]["accepted"], 2)
        self.assertEqual(r["feed"]["state"], "idle")
        self.assertEqual(r["feed"]["ended_transport"], "connected")
        self.feed.stop()
        self.assertEqual(app.control("/current", {})["feed"], r["feed"])
        with app.journal.snapshot() as db:
            rows = db.execute("SELECT event_type, message FROM session_events WHERE session_id=? ORDER BY sequence",
                              (app.paper.journal_id,)).fetchall()
            self.assertEqual(rows[-2]["event_type"], "feed_summary")
            self.assertIn("kegagalan 1", rows[-2]["message"])
            self.assertEqual(rows[-1]["event_type"], "stopped")

    def test_invalid_orderbook_with_open_position_remains_unresolved_after_fresh_snapshot(self):
        self.enter_position()
        # No worker tick between invalid and fresh messages.
        self.feed._accept(frame(self.now, ask="0"))
        self.advance(self.now+timedelta(seconds=1), ask="11010000", bid="11000000")
        app.worker_step(self.feed)
        self.assertEqual(app.journal.recent()[0]["trade_status"], "unresolved")
        self.assertIsNone(app.paper.trade)
        self.assertEqual(app.paper.final_feed["gaps"], 1)

    def test_worker_starts_one_feed_only_and_stops_it(self):
        self.advance(START)
        stop = Event()
        with patch.object(app, "OrderBookFeed", return_value=self.feed) as factory, \
             patch.object(self.feed, "start") as start, patch.object(self.feed, "stop") as close:
            thread = Thread(target=app.worker, args=(stop,))
            thread.start()
            try:
                expires=monotonic()+3
                while app.paper.stream is None and monotonic()<expires:
                    sleep(.01)
                self.assertIs(app.paper.stream, self.feed)
                app.control("/stop", self.result)
            finally:
                stop.set()
                thread.join(3)
            self.assertFalse(thread.is_alive())
            factory.assert_called_once()
            start.assert_called_once()
            close.assert_called_once()
        self.rest_quotes.assert_not_called()
