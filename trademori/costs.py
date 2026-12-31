"""Research-only execution assumptions and immutable public spot rule snapshots."""
from dataclasses import dataclass, asdict
from .model import Settings, D, ZERO, number
from .feed import public
import json


@dataclass(frozen=True)
class ResearchSettings(Settings):
    spread: D = ZERO       # full spread relative to candle price
    tick: D = ZERO         # zero keeps legacy fractional simulated price
    min_size: D = ZERO
    max_size: D = D("1e12")
    fee_rounding: str = "ceil"


def parse_rules(rows):
    if not isinstance(rows, list):
        raise ValueError("Format symbols tidak valid")
    matches = [r for r in rows if isinstance(r, dict) and r.get("symbol") == "BTC"]
    if len(matches) != 1:
        raise ValueError("Aturan BTC spot tidak unik")
    r = matches[0]
    values = {key: number(r[key], "0.000000000001") for key in
              ("minOrderSize", "maxOrderSize", "sizeStep", "tickSize")}
    values["takerFee"] = number(r["takerFee"], "0", ".05")
    values["makerFee"] = number(r["makerFee"], "-.05", ".05")
    lo, hi, step = (values[k] for k in ("minOrderSize","maxOrderSize","sizeStep"))
    if lo > hi or lo % step or hi < step:
        raise ValueError("Minimum/maximum/step BTC tidak konsisten")
    return dict(symbol="BTC", **values)


def snapshot(db, at):
    rules = parse_rules(public("symbols"))
    payload = json.dumps(rules, default=str, sort_keys=True)
    with db:
        cur = db.execute("INSERT INTO market_rules(at,payload) VALUES (?,?)", (str(at), payload))
    return dict(id=cur.lastrowid, at=str(at), rules=rules)


def load_rules(db, ident):
    row = db.execute("SELECT at,payload FROM market_rules WHERE id=?", (ident,)).fetchone()
    if row is None:
        raise ValueError("Snapshot aturan tidak ditemukan")
    return dict(id=ident, at=row[0], rules=parse_rules([json.loads(row[1])]))


def configure(data, snapshot=None):
    base = asdict(Settings.form(data))
    spread = number(data.get("spread", "0"), "0", "5")/100
    rounding = data.get("fee_rounding", "ceil")
    if rounding not in ("ceil", "exact"):
        raise ValueError("Pembulatan fee harus ceil atau exact")
    if snapshot:
        r = snapshot["rules"]
        base.update(step=r["sizeStep"], fee=r["takerFee"])
        return ResearchSettings(**base, spread=spread, fee_rounding=rounding,
                                tick=r["tickSize"], min_size=r["minOrderSize"], max_size=r["maxOrderSize"])
    return ResearchSettings(**base, spread=spread, fee_rounding=rounding)
