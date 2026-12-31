import unittest
from datetime import datetime, timedelta
from trademori.model import Bar, D, STEP
from trademori import validation as v, costs, execution


def candles(n=84, start=datetime(2026,1,5,3)):
    return [Bar(start+i*STEP,D(10000000),D(10010000),D(9990000),D(10000000),D(1))
            for i in range(n)]


class Protocol(unittest.TestCase):
    def test_calendar(self):
        at = datetime(2026,1,10,9)
        self.assertTrue(v.maintenance(at))
        self.assertFalse(v.maintenance(at+timedelta(minutes=130)))
        self.assertFalse(v.maintenance(at-timedelta(days=1)))

    def test_common(self):
        bars = candles()
        book = {b.time:b for b in bars}
        days = [bars[0].time.date()]
        self.assertEqual(v.shared(book,days,[8])[0], days)
        self.assertFalse(v.shared(book,days,[8,14])[0])

    def test_attribution(self):
        c = costs.ResearchSettings(spread=D('.0005'),tick=D(1))
        p,_ = execution.buy(datetime.now(),D(10000001),c.capital,c)
        t = execution.sell(p,D(10000200),'end',p.time,c)
        a = v.attribution(t,D(10000001),D(10000200),c)
        self.assertEqual(a.pop('zero_cost')-sum(a.values())-t['fees'],t['net'])

    def test_aggregate(self):
        from trademori.regime import aggregate, context
        b = candles(65)
        self.assertEqual(len(aggregate(b,60)),5)
        self.assertEqual(len(aggregate(b,15)),21)
        self.assertEqual(context(b)['adx'],0)
        with self.assertRaises(ValueError):
            aggregate(b[:3]+b[4:],15)

    def test_router(self):
        from unittest.mock import patch
        from dataclasses import replace
        from trademori.adaptive import signal
        bars = candles()
        self.assertEqual(signal(bars)['choice'],'cash')
        bars[-1] = replace(bars[-1],high=D(10020000),close=D(10020000))
        with patch('trademori.adaptive.context',return_value=dict(state='up',atr=D(1000),relative_volume=D(2))):
            self.assertEqual(signal(bars)['choice'],'breakout')
            self.assertEqual(signal(bars,'pullback')['choice'],'pullback')
            self.assertEqual(signal(bars,'vwap')['choice'],'cash')

    def test_fixed(self):
        from unittest.mock import patch
        bars = candles()
        cfg = costs.ResearchSettings()
        with patch('trademori.adaptive.signal',return_value=dict(choice='vwap',atr=D(50000))):
            t = v.day_trade(bars,cfg,'adaptive')
        self.assertEqual(t['entered'],'08:05')
        self.assertEqual(t['stop_fraction'],D('.01'))
        self.assertLess(t['net'],0)
        self.assertEqual(t['zero_cost'],0)

    def test_trail(self):
        from trademori.adaptive import trail
        cfg = costs.ResearchSettings()
        p,_ = execution.buy(datetime.now(),D(10000000),cfg.capital,cfg)
        high = trail(p,p.entry*D('1.01'),cfg)
        self.assertGreaterEqual(high.stop,p.entry)
        self.assertEqual(trail(high,p.entry,cfg),high)

    def test_depth(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from contextlib import closing
        import sqlite3
        from trademori.depth import record, imbalance
        from trademori.stream import Quote
        q = Quote(D(101),D(100),datetime.now(),1,0,((101,D(1)),),((100,D(3)),))
        with TemporaryDirectory() as d:
            p = Path(d)/'book.db'
            self.assertEqual(imbalance(q),D('.5'))
            for _ in range(2):
                record(p,'session',q)
            with closing(sqlite3.connect(p)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM samples').fetchone()[0],1)

    def test_series(self):
        import app
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from trademori.storage import Journal
        with TemporaryDirectory() as root:
            j = Journal(Path(root)/'sim.db')
            now = datetime(2026,1,5,11)
            j.initialize(now)
            with patch.multiple(app,journal=j,paper=None,owner=None), patch.object(app.market,'now',return_value=now):
                cfg = dict(capital=5000,fee='.05',slip='.05',adaptive=True,cycles=2)
                with self.assertRaises(ValueError):
                    app.control('/start',dict(cfg,cycles=13))
                started = app.control('/start',cfg)
                prev = app.paper
                with patch.object(prev,'tick',side_effect=lambda s:prev.finish(now,'Tanpa sinyal')):
                    app.worker_step()
                self.assertIsNot(prev,app.paper)
                self.assertEqual(app.paper.remaining,1)
                app.control('/stop',started)
                app.worker_step()
                self.assertFalse(app.paper.active)

    def test_adaptive_paper_depth_gate(self):
        from unittest.mock import patch, Mock
        from trademori.paper import Session
        from trademori.adaptive import AdaptivePaper
        from trademori.stream import Quote
        from trademori.model import Settings
        b = candles()
        at = b[61].time + timedelta(seconds=5)
        for qty, allowed in [(1,False),(3,True)]:
            with self.subTest(qty=qty):
                s = Session(Settings(), b[60].time-timedelta(seconds=1),AdaptivePaper())
                s.last = at-timedelta(seconds=1)
                stream = Mock()
                stream.snapshot.return_value = {}
                ask, bid = D(10000100),D(10000000)
                stream.quote.return_value = Quote(ask,bid,at,1,0,((ask,D(2)),),((bid,D(qty)),))
                ctx = dict(choice='breakout',state='up',adx=D(25),atr=D(50000))
                with patch('trademori.market.now',return_value=at), patch('trademori.market.status'), \
                        patch.object(s,'_signal_window',return_value=b[:61]), \
                        patch('trademori.adaptive.signal',return_value=ctx):
                    s.tick(stream)
                self.assertEqual(s.pos is not None, allowed)
                self.assertIn('imbalance',s.decision)
                if allowed:
                    self.assertEqual(s.cfg.stop,D('.01'))

    def test_session_lengths(self):
        bars = candles(156)
        book = {b.time:b for b in bars}
        for duration in (2,4,8):
            report = v.benchmark(book,[bars[0].time.date()],[8],costs.ResearchSettings(),duration)
            self.assertEqual(report['rows'][0]['trades'],0)
