from contextlib import closing
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from trademori import gateway as gw
from trademori.costs import ResearchSettings
from trademori.model import D


class Gateway(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))/'trial.db'
        self.db = self.enterContext(closing(sqlite3.connect(self.path)))
        gw.initialize(self.db)
        self.cfg = ResearchSettings(tick=D(1),min_size=D('.00001'),max_size=D(5))
        self.order = gw.order('BUY',10000000,'.0001',5000,0,self.cfg)
        self.fake = Mock()
        self.fake.submit.return_value = dict(status=0,data='42')

    def test_locked(self):
        with self.assertRaises(PermissionError):
            gw.GMO().submit(self.order)
        for side,p,q in [('SELL',10000000,'.0001'),('BUY','10.5','.0001'),
                         ('BUY',10000000,'.000011'),('BUY',10000000,'.001')]:
            with self.assertRaises(ValueError):
                gw.order(side,p,q,5000,0,self.cfg)

    def test_timeout_survives_restart(self):
        self.fake.submit.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            gw.rehearse(self.db,'a',self.order,self.fake)
        with closing(sqlite3.connect(self.path)) as db:
            with self.assertRaises(ValueError):
                gw.rehearse(db,'b',self.order,self.fake)
            self.assertEqual(db.execute('SELECT state FROM intents').fetchone()[0],'UNKNOWN')
        self.fake.submit.assert_called_once()
