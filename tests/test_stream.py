from datetime import datetime, timedelta, timezone
import json
from threading import Event, Thread
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from websockets.sync.client import connect
from websockets.sync.server import serve
from trademori.feed import FeedError
from trademori.model import JST
from trademori.stream import OrderBookFeed, SUBSCRIBE, URL, MAX_AGE, SubscriptionError


def frame(at, ask="100", bid="99"):
    return json.dumps(dict(channel="orderbooks", symbol="BTC", asks=[dict(price=ask,size="0.01")], bids=[dict(price=bid,size="0.01")],
                           timestamp=at.replace(tzinfo=JST).astimezone(timezone.utc).isoformat()))


class StreamTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 20)
        self.elapsed = 100
        self.feed = OrderBookFeed(clock=lambda:self.now, timer=lambda:self.elapsed)

    def test_valid_fresh_and_duplicate(self):
        self.feed._accept(frame(self.now))
        q = self.feed.quote()
        self.assertEqual(q.bid, 99)
        self.elapsed += 12
        self.now += timedelta(seconds=12)
        self.feed._accept(frame(q.stamp))
        self.assertEqual(self.feed.quote(), q)
        self.elapsed += 4
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.assertEqual(self.feed.snapshot()["state"], "stale")

    def test_generation_changes_after_gap_or_disconnect(self):
        self.feed._accept(frame(self.now))
        old = self.feed.quote()
        self.elapsed += 16
        self.now += timedelta(seconds=16)
        self.feed._accept(frame(self.now))
        new = self.feed.quote()
        self.assertGreater(new.generation, old.generation)
        self.feed._disconnect("disconnected")
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.now += timedelta(seconds=1)
        self.feed._accept(frame(self.now))
        self.assertGreater(self.feed.quote().generation, new.generation)

    def test_invalid_orderbook_and_stale_timestamp(self):
        for raw in ("not JSON", frame(self.now, ask="0"), frame(self.now, bid="NaN"),
                    frame(self.now, ask="90", bid="99"),
                    frame(self.now-timedelta(seconds=30)), frame(self.now+timedelta(seconds=4))):
            with self.subTest(raw=raw):
                self.feed._accept(raw)
                with self.assertRaises(FeedError):
                    self.feed.quote()
        self.assertEqual(self.feed.snapshot()["rejected"], 6)

    def test_best_prices_and_equal_prices_on_new_timestamp(self):
        item = json.loads(frame(self.now))
        item["asks"].insert(0, dict(price="101", size=".2"))
        item["bids"].insert(0, dict(price="98", size=".2"))
        self.feed._accept(json.dumps(item))
        q = self.feed.quote()
        self.assertEqual((q.ask, q.bid), (100,99))
        self.elapsed += 14
        self.now += timedelta(seconds=14)
        self.feed._accept(frame(self.now))
        self.elapsed += 2
        self.now += timedelta(seconds=2)
        self.assertEqual(self.feed.quote().generation, q.generation)
        self.assertEqual(self.feed.snapshot()["accepted"], 2)

    def test_duplicate_messages_keep_transport_but_not_quote_fresh(self):
        self.feed._accept(frame(self.now))
        previous = self.now
        for seconds in (10, 20, 30, 40, 50, 60, 70):
            self.elapsed = 100+seconds
            self.now = previous+timedelta(seconds=seconds)
            self.feed._accept(frame(previous))
            self.assertFalse(self.feed._silent(100))
        stats = self.feed.snapshot()
        self.assertEqual(stats["transport"], "connected")
        self.assertEqual(stats["quote_state"], "stale")
        self.assertEqual(stats["frame_age"], 0)
        self.assertEqual(stats["snapshot_age"], 70)
        self.assertEqual(stats["duplicates"], 7)
        self.assertEqual(stats["reconnects"], 0)
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.feed._accept(frame(self.now))
        self.assertEqual(self.feed.quote().generation, 1)

    def test_invalid_snapshot_breaks_continuity_and_never_reuses_previous(self):
        self.feed._accept(frame(self.now))
        quote = self.feed.quote()
        item = json.loads(frame(self.now+timedelta(seconds=1)))
        item["bids"] = []
        self.feed._accept(json.dumps(item))
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.assertEqual(self.feed.snapshot()["transport"], "connected")
        self.feed._accept(frame(quote.stamp))
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.now += timedelta(seconds=2)
        self.elapsed += 2
        self.feed._accept(frame(self.now))
        self.assertGreater(self.feed.quote().generation, quote.generation)

    def test_other_channel_and_out_of_order_never_refresh_quote(self):
        self.feed._accept(frame(self.now))
        q = self.feed.quote()
        self.elapsed += 5
        item = json.loads(frame(self.now))
        item["symbol"] = "BTC_JPY"
        self.feed._accept(json.dumps(item))
        self.feed._accept(frame(self.now-timedelta(seconds=1)))
        self.assertEqual(self.feed.quote(), q)
        self.assertEqual(self.feed.snapshot()["frames"], 2)
        self.assertEqual(self.feed.snapshot()["rejected"], 1)

    def test_silence_is_independent_of_freshness(self):
        self.feed._accept(frame(self.now))
        self.elapsed += MAX_AGE + 1
        self.assertFalse(self.feed._silent(100))
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.elapsed = 160
        self.assertTrue(self.feed._silent(100))

    def test_subscription_error_does_not_leak_response_text(self):
        with self.assertRaisesRegex(SubscriptionError, "ERR-5003") as exc:
            self.feed._accept(json.dumps({"error": "ERR-5003 private response"}))
        self.assertNotIn("private response", str(exc.exception))

    def test_reader_does_not_reconnect_when_duplicate_frames_keep_arriving(self):
        at = self.now
        feed = self.feed
        test = self
        sends = []

        class FakeSocket:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def send(self, raw):
                sends.append(json.loads(raw))

            def recv(self, timeout):
                test.elapsed += 10
                test.now += timedelta(seconds=10)
                if test.elapsed > 170:
                    feed._stop.set()
                return frame(at)

        with patch.object(feed, "_connect", return_value=FakeSocket()) as connector, \
             patch("trademori.stream._next_subscription", 0):
            feed._run()
        connector.assert_called_once()
        self.assertEqual(sends, [SUBSCRIBE])
        self.assertGreater(feed.snapshot()["duplicates"], 3)
        self.assertEqual(feed.snapshot()["failures"], 0)
        self.assertEqual(feed.snapshot()["reconnects"], 0)

    def test_reader_reconnects_only_after_book_silence(self):
        feed = self.feed
        test = self
        close_states = []

        class SilentSocket:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                # The quote is already invalidated before the close handshake.
                close_states.append(feed.snapshot()["transport"])

            def send(self, raw):
                pass

            def recv(self, timeout):
                test.elapsed += 10
                raise TimeoutError

        # End the loop at the retry wait instead of sleeping; no live socket.
        with patch.object(feed, "_connect", return_value=SilentSocket()), \
             patch("trademori.stream._next_subscription", 0), \
             patch.object(feed._stop, "wait", side_effect=lambda seconds: seconds > 1):
            feed._run()
        stats = feed.snapshot()
        self.assertEqual(self.elapsed, 160)
        self.assertEqual(close_states, ["reconnecting"])
        self.assertEqual(stats["failures"], 1)
        self.assertIn("60 detik", stats["last_error"])
        self.assertEqual(stats["reconnects"], 0)

    def test_local_websocket_subscription_reconnect_and_stop(self):
        received = []
        allow_disconnect = Event()
        connected_twice = Event()
        def handler(ws):
            received.append(json.loads(ws.recv(timeout=2)))
            ws.send(frame(datetime.now(JST).replace(tzinfo=None)))
            if len(received) == 1:
                allow_disconnect.wait(3)
                ws.close()
            else:
                connected_twice.set()
                try:
                    ws.recv(timeout=5)
                except Exception:
                    pass
        with serve(handler, "127.0.0.1", 0) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            def connector(url, **kw):
                self.assertEqual(url, URL)
                return connect(f"ws://127.0.0.1:{server.socket.getsockname()[1]}", proxy=None, **kw)
            f = OrderBookFeed(connector)
            def wait_quote():
                deadline = monotonic()+5
                while monotonic() < deadline:
                    try:
                        return f.quote()
                    except FeedError:
                        sleep(.01)
                self.fail("No ticker")
            try:
                with patch("trademori.stream.random.uniform", return_value=0):
                    f.start()
                    before = wait_quote()
                    allow_disconnect.set()
                    self.assertTrue(connected_twice.wait(5))
                    after = wait_quote()
                    self.assertGreater(after.generation, before.generation)
                    self.assertEqual(received, [SUBSCRIBE, SUBSCRIBE])
                    self.assertEqual(f.snapshot()["reconnects"], 1)
            finally:
                allow_disconnect.set()
                f.stop()
                server.shutdown()
                worker.join(2)
            self.assertFalse(f._thread.is_alive())
            self.assertEqual(f.snapshot()["state"], "idle")
