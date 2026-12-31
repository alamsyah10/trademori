from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from urllib.error import HTTPError, URLError
import socket
from datetime import datetime
import ssl
import app
from trademori import market
from trademori.feed import public, FeedError, RateLimiter

def response(data=b'{"status":0,"data":{"status":"OPEN"}}'):
    return BytesIO(data)

class FeedTests(TestCase):
    def setUp(self):
        self.open = patch('trademori.feed.urlopen').start()
        patch('trademori.feed.sleep').start()
        self.limiter = RateLimiter(interval=0)
        patch('trademori.feed.REST', self.limiter).start()
        self.addCleanup(patch.stopall)

    def test_transient(self):
        self.open.side_effect = [URLError(TimeoutError()),response()]
        self.assertEqual(public('status')["status"], "OPEN")
        self.assertEqual(self.open.call_count,2)

    def test_http(self):
        for code in [403,429,503]:
            self.open.reset_mock()
            self.limiter.success()
            self.open.side_effect=HTTPError("https://example.invalid",code,"error",{},None)
            with self.assertRaisesRegex(FeedError,f"status.*HTTP {code}"):
                public("status")
            self.assertEqual(self.open.call_count,2 if code==503 else 1)

    def test_cert(self):
        self.open.side_effect=URLError(ssl.SSLCertVerificationError())
        with self.assertRaisesRegex(FeedError,"ticker.*TLS"):
            public("ticker?symbol=BTC")
        self.assertEqual(self.open.call_count,1)

    def test_dns(self):
        self.open.side_effect=URLError(socket.gaierror())
        with self.assertRaisesRegex(FeedError,"klines.*DNS"):
            public("klines?symbol=BTC&interval=5min&date=20261228")

    def test_bad_content(self):
        self.open.side_effect=[response(b'<html>private</html>'),response(b'<html>private</html>')]
        with self.assertRaisesRegex(FeedError,"JSON") as err:
            public("status")
        self.assertNotIn("private", str(err.exception))

    def test_api(self):
        self.open.return_value=response(b'{"status":1,"messages":[{"message_code":"ERR-123"}]}')
        with self.assertRaisesRegex(FeedError,"ERR-123"):
            public("status")

    def test_check(self):
        self.open.side_effect=URLError(socket.gaierror())
        results=market.diagnose()
        self.assertEqual(len(results),3)
        self.assertTrue(all(not r["ok"] and "DNS" in r["message"] for r in results))

    def test_rest_check_reports_trade_age_without_treating_it_as_socket_age(self):
        now = datetime(2026, 1, 2, 20)
        with patch.object(market, "now", return_value=now), \
             patch.object(market, "public", return_value=[
                 dict(symbol="BTC", bid="100", ask="101", timestamp="2026-01-02T10:55:00Z")]), \
             patch.object(market, "status", return_value="OPEN"), \
             patch.object(market, "day_bars", return_value=[1]):
            results = market.diagnose()
            self.assertTrue(all(r["ok"] for r in results))
            self.assertIn("300 dtk lalu", results[1]["message"])
            self.assertIn("bukan usia koneksi", results[1]["message"])
            with self.assertRaises(FeedError):
                market.ticker()

    @patch.object(app.journal, "save", return_value=None)
    def test_fail_after_start(self, save):
        with patch.object(app, "paper", None), patch.object(app,"owner",None):
            with patch.object(market, "quotes",return_value=(100,99,market.now())):
                start=app.control("/start",dict(capital=5000,fee=.05,slip=.05))
            self.assertTrue(start["active"])
            self.open.side_effect=URLError(TimeoutError())
            with patch.object(app.journal, "halted", return_value=False):
                app.worker_step()
            end=app.control("/tick",dict(id=start["id"]))
            self.assertTrue(end["active"])
            self.assertIsNone(end["bid"])
            self.assertIsNone(end["trade"])
            self.assertIn("Timeout",end["failure"])
            self.assertIn(start["notes"][-1],end["notes"])

    def test_rate_limit_shared_between_endpoints(self):
        self.open.return_value = response(b'{"status":1,"messages":[{"message_code":"ERR-5003"}]}')
        with self.assertRaisesRegex(FeedError, "ERR-5003"):
            public("status")
        with self.assertRaisesRegex(FeedError, "cooldown|rate limit"):
            public("ticker?symbol=BTC")
        self.assertEqual(self.open.call_count, 1)
        with patch("trademori.feed.monotonic", return_value=self.limiter.cooldown_until + 1):
            self.open.return_value = response()
            public("status")
        self.assertEqual(self.limiter.strikes, 0)

    def test_limiter_spacing_and_backoff(self):
        gate = RateLimiter()
        at = [100.0]
        with patch("trademori.feed.monotonic", side_effect=lambda: at[0]), \
                patch("trademori.feed.sleep", side_effect=lambda n: at.__setitem__(0, at[0]+n)), \
                patch("trademori.feed.random.uniform", return_value=0):
            with gate.request():
                pass
            with gate.request():
                self.assertAlmostEqual(at[0], 101.1)
                gate.limited()
            self.assertAlmostEqual(gate.cooldown_until, 106.1)
            with self.assertRaises(FeedError):
                with gate.request():
                    self.fail("Request escaped cooldown")
            at[0] = 107
            with gate.request():
                gate.limited("30")
            self.assertEqual(gate.cooldown_until, 137)

    def test_http_429_honors_retry_after(self):
        self.open.side_effect = HTTPError("https://example.invalid",429,"error",{"Retry-After":"90"},None)
        with self.assertRaisesRegex(FeedError, "HTTP 429"):
            public("status")
        from time import monotonic
        self.assertGreater(self.limiter.cooldown_until-monotonic(), 89)
