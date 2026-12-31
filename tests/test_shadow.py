from unittest import TestCase
from trademori.shadow import simulate, report
from trademori.model import Settings, D


class ShadowTests(TestCase):
    def test_partial(self):
        r = simulate([(D(1000), D(1)), (D(999), D(2))], "BUY", D(3), Settings())
        self.assertEqual((r["filled"], r["cancelled"], r["state"]), (2, 1, "partial_cancelled"))
        r = simulate([(D(1000), D(1)), (D(999), D(2))], "SELL", D(3), Settings())
        self.assertEqual(r["filled"], 1)

    def test_shadow_journal(self):
        from test_paper_stream import PaperStreamTests
        import app
        test = PaperStreamTests()
        self.addCleanup(test.doCleanups)
        test.setUp()
        test.enter_position()
        sid = app.paper.journal_id
        with app.journal.snapshot() as db:
            self.assertIsNone(report(db, sid)["net_jpy"])
        app.control("/stop", test.result)
        with app.journal.snapshot() as db:
            r = report(db, sid)
            self.assertEqual(r["residual_btc"], 0)
            self.assertLess(r["net_jpy"], 0)
