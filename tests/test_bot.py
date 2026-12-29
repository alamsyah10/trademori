from datetime import datetime, timedelta
import unittest
from unittest.mock import patch
from dataclasses import replace
from decimal import Decimal as D
from trademori.model import Settings, Bar, STEP
from trademori import market
from trademori.backtest import simulate
from trademori.execution import buy, sell, exit_price, fee
from trademori.strategy import breakout
from trademori.paper import Session
import app

CFG = Settings()
T = datetime(2025, 1, 2, 20)


def sample():
    block = [Bar.parse(T + STEP*i, (10000000,10000100,9999900,10000000,10)) for i in range(24)]
    block[3] = Bar.parse(T+STEP*3,(10000000,10000300,10000000,10000200,20))
    return block


class Tests(unittest.TestCase):
    def test_signal(self):
        bars = sample()
        self.assertFalse(breakout(bars[:3]))
        self.assertTrue(breakout(bars[:4]))
        bars[3] = replace(bars[3], volume=D(10))
        self.assertFalse(breakout(bars[:4]))

    def test_next_open(self):
        bars = sample()
        bars[4] = replace(bars[4], open=D("10000050"))
        trade, = simulate(bars,20,CFG)["trades"]
        self.assertEqual(trade["entry"],D("10000050")*D("1.0005"))
        self.assertEqual(trade["entered"],"20:20")
        self.assertEqual(trade["reason"],"Akhir sesi")
        self.assertLess(trade["net"],0)

    def test_constraints(self):
        for price in [5000000,10000000,17000000,30000000]:
            pos,_=buy(T,D(price),D(5000),CFG)
            self.assertEqual(pos.units % CFG.step,0)
            value = pos.units * pos.entry
            self.assertLessEqual(value+fee(value,CFG),5000)
            self.assertLessEqual(pos.planned_loss,25)
            self.assertEqual(-sell(pos,pos.stop,"Stop",T,CFG)["net"],pos.planned_loss)

    def test_capital(self):
        self.assertIsNone(buy(T,D(10000000),D(50),CFG)[0])
        with self.assertRaises(ValueError):
            Settings.form(dict(capital=5001,fee=0,slip=0))

    def test_high_costs(self):
        cfg=replace(CFG, fee=D(".02"))
        self.assertIsNone(buy(T,D(8000000),D(5000),cfg)[0])

    def test_both_touched_and_gap(self):
        pos,_=buy(T,D(10000000),D(5000),CFG)
        wide = Bar.parse(T, (10000000,11000000,9000000,10000000,15))
        self.assertEqual(exit_price(pos,wide,True),(pos.stop,"Stop"))
        gap = replace(wide, open=wide.low)
        self.assertEqual(exit_price(pos,gap,False),(wide.low,"Stop"))
        self.assertLess(sell(pos,wide.low,"Stop",T,CFG)["net"],-25)

    def test_missing_data(self):
        with self.assertRaises(ValueError):
            simulate(sample()[1:],20,CFG)
        with self.assertRaises(ValueError):
            simulate(sample()+sample(),20,CFG)

    def test_validation(self):
        for x in ["inf","NaN","0","-1"]:
            with self.assertRaises(ValueError):
                Bar.parse(T,(x,100,1,50,1))
        with self.assertRaises(ValueError):
            market.from_csv("time,open,high,low,close,volume\nfoo,10,11,9,10,1")
        b,=market.from_csv("time,open,high,low,close,volume\n2025-01-02T11:00:00Z,10,11,9,10,1")
        self.assertEqual(b.time,T)

    def test_summary(self):
        result=simulate(market.demo(20),20,CFG)
        self.assertEqual(len(result["curve"]),30)
        self.assertEqual(result["balance"],5000+sum(t["net"] for t in result["trades"]))
        self.assertEqual(len(set(t["day"] for t in result["trades"])),len(result["trades"]))

    @patch("trademori.market.public")
    def test_spot_only(self,read):
        read.return_value=[dict(openTime="1735815600000",open="10",close="11",high="11",low="10",volume=".5")]
        b,=market.day_bars(T.date())
        self.assertEqual(b.time,T)
        read.assert_called_once_with("klines?symbol=BTC&interval=5min&date=20250102")

    @patch("trademori.market.now",return_value=T)
    @patch("trademori.market.public")
    def test_stale_quote(self,read,clock):
        read.side_effect=[{"status":"OPEN"},[dict(bid="3",ask="4",symbol="BTC",timestamp="2025-01-02T10:55:00Z")]]
        with self.assertRaises(ValueError):
            market.quotes()

    @patch("trademori.market.now")
    def test_no_resume(self,clock):
        s=Session(CFG,T)
        clock.return_value=T+timedelta(seconds=46)
        self.assertFalse(s.tick()["active"])
        self.assertFalse(s.tick()["active"])

    @patch("trademori.market.day_bars")
    @patch("trademori.market.quotes")
    @patch("trademori.market.now")
    def test_paper(self,clock,quote,bars):
        bars.return_value=sample()
        s=Session(CFG,T-timedelta(seconds=1))
        for i in range(0,1211,10):
            at=T+timedelta(seconds=i)
            clock.return_value=at
            quote.return_value=(D(10010000),D(10000000),at)
            report=s.tick()
            if i<=1200:
                self.assertIsNone(report["position"])
        self.assertTrue(report["position"])
        self.assertTrue(report["active"])
        self.assertEqual(report["position"]["entry"],D(10010000)*D("1.0005"))
        clock.return_value=at+timedelta(seconds=10)
        quote.return_value=(D(11000001),D(11000000),clock.return_value)
        self.assertEqual(s.tick()["trade"]["reason"],"Target")
        self.assertFalse(s.active)

    def test_recovery_before_entry(self):
        s = Session(CFG, T)
        s.connection_error(T+timedelta(seconds=10), "Timeout")
        at = T+timedelta(seconds=70)
        with patch.object(market, "now", return_value=at), patch.object(market, "quotes", return_value=(D(10000001), D(10000000), at)):
            r = s.tick()
        self.assertTrue(r["active"])
        self.assertIsNone(r["failure"])

    def test_unresolved_position(self):
        s = Session(CFG, T)
        s.pos, _ = buy(T, D(10000000), CFG.capital, CFG)
        r = s.connection_error(T+timedelta(seconds=10), "Timeout")
        self.assertFalse(r["active"])
        self.assertTrue(r["unresolved"])
        self.assertIsNotNone(r["position"])
        self.assertIsNone(r["trade"])

    @patch.object(app.journal, "save", return_value=None)
    def test_poll_is_read_only(self, save):
        with patch.object(app, "paper", None), patch.object(app, "owner", None), patch.object(market, "quotes") as quote:
            r = app.control("/start", dict(capital=5000,fee=.05,slip=.05))
            self.assertEqual(app.control("/current", {})["id"], r["id"])
            app.control("/tick", dict(id=r["id"]))
            quote.assert_not_called()
            save.assert_called_once()

    def test_retry_expiry(self):
        s = Session(CFG, T)
        s.connection_error(T+timedelta(seconds=10), "Timeout")
        self.assertFalse(s.connection_error(T+timedelta(seconds=130), "Timeout")["active"])

    def test_no_live_mode(self):
        with self.assertRaises(ValueError):
            app.history(dict(source="live",capital=5000,hour=20,slip=.05,fee=.05))
