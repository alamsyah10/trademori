from unittest import TestCase
from trademori.search import fit, choices
from trademori.comparison import default_strategies
from trademori.model import Settings
from trademori.market import demo


class SearchTests(TestCase):
    def test_grid(self):
        bars = demo(20, 60)
        for rule in default_strategies():
            grid = choices(rule, Settings())
            self.assertEqual(len(set(grid)), 6)
            for r, _ in grid:
                r.triggered(bars[60-r.warmup:60], bars[60:70])

    def test_minimum_and_tie(self):
        rule = default_strategies()[0]
        def score(r, c):
            return dict(trades=1 if r == rule else 5, net_pnl=100 if r == rule else 2)
        (best, cfg, _), rows = fit(rule, Settings(), score, True, 3)
        self.assertEqual(best.params["opening"], 6)
        self.assertEqual(cfg, Settings())
        self.assertEqual(len(rows), 6)
