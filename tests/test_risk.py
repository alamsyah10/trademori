from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from trademori.storage import Journal
from trademori.risk import change, evaluate, guard
from trademori.model import Settings
from trademori.paper import Session


class RiskTests(TestCase):
    def setUp(self):
        self.t = datetime(2026, 2, 2, 12)
        self.j = Journal(Path(self.enterContext(TemporaryDirectory()))/"a.db")
        self.j.initialize(self.t)
        self.db = self.enterContext(self.j._connect())

    def test_halt(self):
        change(self.db, self.t, "halt", "test")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "Halt"):
            self.j.save(Session(Settings(), self.t))
        change(self.db, self.t, "resume", "ok")
        guard(self.db, self.t, 1001, 1000)
        with self.assertRaisesRegex(ValueError, "Spread"):
            guard(self.db, self.t, 1004, 1000)

    def test_losses(self):
        for i in range(3):
            session = Session(Settings(), self.t)
            session.finish(self.t, "test")
            self.j.save(session)
            self.db.execute("INSERT INTO trades VALUES (?,'closed',?,1,1,1,1,1,?,1,0,-25,'stop')",
                            (session.journal_id, self.t.isoformat(), self.t.isoformat()))
            self.db.commit()
        r = evaluate(self.db, self.t)
        self.assertEqual((r["day"], r["streak"], r["drawdown"]), (-75, 3, 75))
        self.assertEqual(len(r["reasons"]), 4)
        self.assertEqual(evaluate(self.db, self.t+timedelta(hours=13))["reasons"], ["Tiga kerugian beruntun"])

    def test_review(self):
        session = Session(Settings(), self.t)
        self.j.save(session)
        self.db.execute("INSERT INTO trades VALUES (?,'open',?,1,1,1,1,1,NULL,NULL,NULL,NULL,NULL)",
                        (session.journal_id, self.t.isoformat()))
        self.db.commit()
        self.j.initialize(self.t)
        with self.assertRaisesRegex(ValueError, "Posisi"):
            guard(self.db, self.t)
        change(self.db, self.t, "review", "no fill inferred", session.journal_id)
        guard(self.db, self.t)
        self.assertEqual(self.db.execute("SELECT status FROM trades").fetchone()[0], "unresolved")
