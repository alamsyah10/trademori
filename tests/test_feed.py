from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from urllib.error import HTTPError, URLError
import socket
import ssl
import app
from trademori import market
from trademori.feed import public, FeedError

def response(data=b'{"status":0,"data":{"status":"OPEN"}}'):
    return BytesIO(data)

class FeedTests(TestCase):
    def setUp(self):
        self.open = patch('trademori.feed.urlopen').start()
        patch('trademori.feed.sleep').start()
        self.addCleanup(patch.stopall)

    def test_transient(self):
        self.open.side_effect = [URLError(TimeoutError()),response()]
        self.assertEqual(public('status')["status"], "OPEN")
        self.assertEqual(self.open.call_count,2)

    def test_http(self):
        for code in [403,429,503]:
            self.open.reset_mock()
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

    @patch.object(app.journal, "save", return_value=None)
    def test_fail_after_start(self, save):
        with patch.object(app, "paper", None), patch.object(app,"owner",None):
            with patch.object(market, "quotes",return_value=(100,99,market.now())):
                start=app.control("/start",dict(capital=5000,fee=.05,slip=.05))
            self.assertTrue(start["active"])
            self.open.side_effect=URLError(TimeoutError())
            app.worker_step()
            end=app.control("/tick",dict(id=start["id"]))
            self.assertTrue(end["active"])
            self.assertIsNone(end["bid"])
            self.assertIsNone(end["trade"])
            self.assertIn("Timeout",end["failure"])
            self.assertIn(start["notes"][-1],end["notes"])
