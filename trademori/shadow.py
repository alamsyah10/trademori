"""Local IOC simulation from observed depth. Never changes the paper position."""
from decimal import Decimal as D, ROUND_CEILING
import json


def simulate(levels, side, quantity, cfg):
    if side not in ("BUY", "SELL") or quantity <= 0:
        raise ValueError("Invalid intent")
    buy = side == "BUY"
    levels = sorted(levels, reverse=not buy)
    if not levels or len(set(p for p, _ in levels)) != len(levels):
        raise ValueError("Invalid depth")
    limit = levels[0][0] * (1+cfg.slip if buy else 1-cfg.slip)
    left, total, fills = quantity, D(0), []
    for price, size in levels:
        if price <= 0 or size <= 0:
            raise ValueError("Invalid level")
        if not left or (price > limit if buy else price < limit):
            break
        units = min(left, size)
        total += units*price
        left -= units
        fills.append([price, units])
    state = "filled" if not left else "partial_cancelled" if fills else "cancelled"
    return dict(requested=quantity, filled=quantity-left, cancelled=left,
                state=state, limit=limit, fills=fills, gross=total,
                fee=(total*cfg.fee).to_integral_value(rounding=ROUND_CEILING))


def record(db, session):
    for side, quote in session.books.items():
        if db.execute("SELECT 1 FROM shadow_orders WHERE session_id=? AND side=?",
                      (session.journal_id, side)).fetchone():
            continue
        if side == "BUY":
            units = (session.entry_position or session.pos).units
            levels = quote.asks
        else:
            row = db.execute("SELECT filled FROM shadow_orders WHERE session_id=? AND side='BUY'",
                             (session.journal_id,)).fetchone()
            if not row or not D(row[0]):
                continue
            units = D(row[0])
            levels = quote.bids
        if not levels:
            continue
        try:
            result = simulate(levels, side, units, session.cfg)
        except ValueError:
            continue
        db.execute("INSERT INTO shadow_orders VALUES (?,?,?,?,?,?,?)",
                   (session.journal_id, side, quote.stamp.isoformat()+"+09:00", str(units),
                    str(result["filled"]), result["state"], json.dumps(result, default=str)))


def report(db, sid):
    rows = db.execute("SELECT side,detail FROM shadow_orders WHERE session_id=?", (sid,))
    orders = {side: json.loads(raw) for side, raw in rows}
    if "BUY" not in orders:
        raise ValueError("No recorded entry depth")
    buy, sell = orders["BUY"], orders.get("SELL")
    residual = D(buy["filled"]) - (D(sell["filled"]) if sell else 0)
    net = None
    if sell and not residual:
        net = D(sell["gross"])-D(buy["gross"])-D(buy["fee"])-D(sell["fee"])
    return dict(session=sid, orders=orders, residual_btc=residual, net_jpy=net)


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from .storage import Journal
    p = argparse.ArgumentParser()
    p.add_argument("session")
    a = p.parse_args()
    with Journal(Path(__file__).resolve().parents[1]/"data/trademori.db").snapshot() as db:
        print(json.dumps(report(db, a.session), default=str))
