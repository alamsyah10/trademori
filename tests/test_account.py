from unittest import TestCase
from unittest.mock import patch
from trademori import account


class AccountTests(TestCase):
    @patch.object(account, "HTTPSConnection")
    def test_get_only(self, factory):
        conn = factory.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"status":0,"data":[]}'
        for resource in ["orders", "assets", "fills"]:
            self.assertEqual(account.get(resource, "abc", "private"), [])
            method, path = conn.request.call_args.args
            self.assertEqual(method, "GET")
            self.assertTrue(path.startswith("/private/v1/"))
            self.assertNotIn("private", str(conn.request.call_args.kwargs))
        with self.assertRaises(KeyError):
            account.get("order", "abc", "private")
        response.status = 302
        with self.assertRaises(RuntimeError):
            account.get("assets", "abc", "private")
        self.assertEqual(conn.request.call_count, 4)
        self.assertEqual(conn.close.call_count, 4)

    def test_reconcile(self):
        assets = [dict(symbol="JPY", available="10"), dict(symbol="BTC", available="0")]
        page = dict(list=[])
        self.assertFalse(account.reconcile(assets, page, page, 10, 0)["differences"])
        r = account.reconcile(assets, dict(list=[{}]), page, 9, 0)
        self.assertEqual(len(r["differences"]), 2)
        with self.assertRaises(KeyError):
            account.reconcile(assets, {}, page, 10, 0)
