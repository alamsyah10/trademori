from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import sqlite3

from trademori import ops
from trademori.model import Settings
from trademori.paper import Session


class OpsTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root/"test.db"
        self.j = ops.Journal(self.path)
        self.at = datetime(2026, 1, 1)
        self.j.initialize(self.at)

    def test_exclusive(self):
        with ops.exclusive(self.path):
            with self.assertRaises(OSError), ops.exclusive(self.path):
                self.fail("Second writer")
        with ops.exclusive(self.path):
            pass

    def test_roundtrip(self):
        self.j.save(Session(Settings(), self.at))
        backup = self.root/"backup.db"
        ops.copy_db(self.path, backup)
        with self.assertRaises(FileExistsError):
            ops.copy_db(backup, self.path)
        restored = self.root/"restored.db"
        ops.copy_db(backup, restored)
        self.assertEqual(len(ops.inspect(restored)["running"]), 1)
        ops.Journal(restored).initialize(self.at)
        self.assertFalse(ops.inspect(restored)["running"])
        self.assertEqual(ops.Journal(restored).recent()[0]["status"], "interrupted")

    def test_upgrade(self):
        with self.j._connect() as db:
            db.executescript("DROP TABLE risk_events; DROP TABLE shadow_orders; PRAGMA user_version=1;")
        self.j.initialize(self.at)
        self.assertEqual(ops.inspect(self.path)["schema"], 3)

    def test_bad_backup(self):
        bad = self.root/"bad.db"
        bad.write_bytes(b"broken")
        with self.assertRaises(sqlite3.DatabaseError):
            ops.copy_db(bad, self.root/"target.db")
        self.assertFalse((self.root/"target.db").exists())
