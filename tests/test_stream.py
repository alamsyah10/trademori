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
from trademori.stream import TickerFeed, SUBSCRIBE, URL


def frame(at, ask="100", bid="99"):
    return json.dumps(dict(channel="ticker", symbol="BTC", ask=ask, bid=bid,
                           timestamp=at.replace(tzinfo=JST).astimezone(timezone.utc).isoformat()))


class StreamTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, 20)
        self.elapsed = 100
        self.feed = TickerFeed(clock=lambda:self.now, timer=lambda:self.elapsed)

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
        self.feed._invalidate("reconnecting", "disconnected")
        with self.assertRaises(FeedError):
            self.feed.quote()
        self.now += timedelta(seconds=1)
        self.feed._accept(frame(self.now))
        self.assertGreater(self.feed.quote().generation, new.generation)

    def test_invalid_ticker_and_stale_timestamp(self):
        for raw in ("not JSON", frame(self.now, ask="0"), frame(self.now, bid="NaN"),
                    frame(self.now-timedelta(seconds=30)), frame(self.now+timedelta(seconds=4))):
            with self.subTest(raw=raw), self.assertRaises(FeedError):
                self.feed._accept(raw)
        self.assertEqual(self.feed.snapshot()["state"], "connecting")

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
            f = TickerFeed(connector)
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
