"""Fixed research grid. Selection accepts only a training evaluator."""
from dataclasses import replace
from .model import D
from .strategy import DEFAULT, Strategy, select

VARIANTS = {
    DEFAULT: [dict(opening=6), dict(opening=9)],
    "ema_crossover": [dict(fast=9,slow=21), dict(fast=12,slow=26)],
    "rsi_reversion": [dict(period=7,threshold=25), dict(period=21,threshold=35)],
    "bollinger_bands": [dict(period=15,deviation="1.5"), dict(period=30,deviation="2.5")],
}


def choices(rule, cfg):
    rules = [rule]
    for params in VARIANTS[rule.name]:
        rules.append(Strategy(DEFAULT, tuple(params.items())) if rule.name == DEFAULT else
                     select(dict(strategy=rule.name, params=params)))
    return [(r, c) for r in rules for c in
            (cfg, replace(cfg, stop=D(".012"), target=D(".024")))]


def describe(rule, cfg):
    return dict(**rule.describe(), stop=cfg.stop, target=cfg.target)


def fit(rule, cfg, score, optimize, minimum):
    grid = choices(rule, cfg) if optimize else [(rule, cfg)]
    ranked = [(r, c, score(r, c)) for r, c in grid]
    qualified = [row for row in ranked if row[2]["trades"] >= minimum]
    winner = max(qualified, key=lambda row: row[2]["net_pnl"]) if qualified else ranked[0]
    return winner, [dict(**describe(r, c), trades=m["trades"], net_pnl=m["net_pnl"])
                    for r, c, m in ranked]
