"""Local Research Lab HTTP tests."""
from tempfile import TemporaryDirectory
from pathlib import Path
from http.client import HTTPConnection
import json
from threading import Thread
import unittest
from unittest.mock import patch

import app
from trademori import research


class LabHttpTests(unittest.TestCase):
    def setUp(self):
        self.server = self.enterContext(app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler))
        worker = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.payload = {}
        path = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(research, "DATA", path))

    def post(self, payload=None, expected=200, **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            conn.request("POST", "/lab/catalog", json.dumps(self.payload if payload is None else payload),
                         headers={"Content-Type": "application/json", "X-Session": app.TOKEN, **headers})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, expected, body)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return json.loads(body)
        finally:
            conn.close()

    def test_requires_session(self):
        self.post(expected=403, **{"X-Session": ""})

    def test_empty_catalog(self):
        self.assertEqual(self.post()["items"], [])
        self.post({"id": 7}, expected=400)
