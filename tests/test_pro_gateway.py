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

    def test_partial_restart_and_replay(self):
        gw.rehearse(self.db,'a',self.order,self.fake)
        snap = dict(self.order,orderId=42,status='ORDERED',executedSize='.00005')
        f = dict(symbol='BTC',side='BUY',orderId=42,executionId=91,size='.00005',price=10000000,fee=1)
        self.assertEqual(gw.reconcile(self.db,'a',snap,[f])['state'],'PARTIAL')
        with closing(sqlite3.connect(self.path)) as db:
            for fills in ([f,f], [], [dict(f,fee=2)], [dict(f,orderId=40)]):
                with self.assertRaises(ValueError):
                    gw.reconcile(db,'a',snap,fills)
            snap.update(status='EXECUTED',executedSize='.0001')
            for _ in range(2):
                result = gw.reconcile(db,'a',snap,[f,dict(f,executionId=92)])
                self.assertEqual(result['state'],'FILLED')
            self.assertEqual(db.execute('SELECT count(*) FROM executions').fetchone()[0],2)
            self.assertTrue(gw.check_balances(dict(JPY=5000,BTC=0),dict(JPY=3998,BTC='.0001'),result))
            with self.assertRaises(ValueError):
                gw.check_balances(dict(JPY=5000,BTC=0),dict(JPY=4000,BTC='.0001'),result)
            with self.assertRaises(sqlite3.IntegrityError):
                gw.rehearse(db,'a',self.order,self.fake)
            self.fake.submit.assert_called_once()

    def test_cancel(self):
        gw.rehearse(self.db,'a',self.order,self.fake)
        snap = dict(self.order,orderId=42,status='CANCELED',executedSize='0')
        self.assertEqual(gw.reconcile(self.db,'a',snap,[])['state'],'CANCELED')
        with self.assertRaises(ValueError):
            gw.reconcile(self.db,'a',dict(snap,status='ORDERED'),[])
