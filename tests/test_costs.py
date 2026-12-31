from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
import sqlite3
from trademori import costs, research
from trademori.model import D, Settings
from trademori.execution import buy, fee, fill_price


RULE = dict(symbol="BTC", minOrderSize=".0001", maxOrderSize="5", sizeStep=".0001",
            tickSize="1", takerFee=".0005", makerFee="-.0001")


class CostTests(TestCase):
    def test_rule_snapshot_and_price_rounding(self):
        with sqlite3.connect(":memory:") as db:
            research.init(db)
            with patch.object(costs, "public", return_value=[RULE, dict(RULE,symbol="BTC_JPY")]):
                snap = costs.snapshot(db, datetime(2026, 1, 2))
            read = costs.load_rules(db, snap["id"])
            self.assertEqual(snap, read)
            cfg = costs.configure(dict(capital=5000,fee=5,slip="0.05",spread="0.10",fee_rounding="exact"), read)
            self.assertEqual(cfg.fee, D(".0005"))
            self.assertEqual(fill_price(D("1001"),cfg,True), D(1003))
            self.assertEqual(fill_price(D("1001"),cfg,False), D(999))
            self.assertEqual(fee(D("1001"),cfg), D(".5005"))
            self.assertEqual(fee(D("1001"),Settings()), D(1))

    def test_size_constraints(self):
        cfg = costs.ResearchSettings(step=D(".0001"), min_size=D(".0003"),max_size=D(".001"))
        pos, reason = buy(datetime(2026,1,1),D("10000000"),D(500),cfg)
        self.assertIsNone(pos)
        self.assertTrue(reason)
        pos, reason = buy(datetime(2026,1,1),D(1000000),D(5000),cfg)
        self.assertIsNotNone(pos)
        self.assertLessEqual(pos.units, cfg.max_size)
        self.assertEqual(pos.units % cfg.step,0)
        with self.assertRaises(ValueError):
            costs.parse_rules([dict(RULE,minOrderSize=".00015")])
