"""BTC spot adapter boundary. Production submission stays locked in 0.9.x."""
import json
from .model import number
from .execution import fee


def order(side, price, size, jpy, btc, cfg):
    """Build only limit orders with a snapshot and explicit available balances."""
    p, q = number(price,'0.00000001'), number(size,'0.00000001')
    if side not in ('BUY','SELL') or cfg.tick <= 0 or p % cfg.tick or q % cfg.step:
        raise ValueError('Snapshot, side, tick or lot invalid')
    if not cfg.min_size <= q <= cfg.max_size or p*q > cfg.capital:
        raise ValueError('Order outside limits')
    if side == 'BUY' and p*q + fee(p*q,cfg) > number(jpy):
        raise ValueError('Insufficient cash')
    if side == 'SELL' and q > number(btc):
        raise ValueError('Insufficient BTC')
    return dict(symbol='BTC',side=side,executionType='LIMIT',timeInForce='FAS',
                price=format(p,'f'),size=format(q,'f'))


class GMO:
    path = '/v1/order'

    def submit(self, payload):
        raise PermissionError("Live order terkunci. Tidak ada permintaan terkirim.")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS intents(
        ref TEXT PRIMARY KEY NOT NULL, payload TEXT NOT NULL,
        state TEXT NOT NULL, exchange_id TEXT UNIQUE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS executions(
        execution_id TEXT PRIMARY KEY NOT NULL, ref TEXT NOT NULL,
        price TEXT NOT NULL, size TEXT NOT NULL, fee TEXT NOT NULL)""")


def rehearse(db, ref, payload, simulator):
    """Offline fake exchange only. Persist ambiguity BEFORE handing off."""
    if not isinstance(ref,str) or not ref.strip() or isinstance(simulator,GMO):
        raise ValueError('Rehearsal requires a reference and simulated transport')
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM intents WHERE state NOT IN ('FILLED','CANCELED')").fetchone():
            raise ValueError('Reconcile previous request first')
        db.execute("INSERT INTO intents VALUES(?,?,'UNKNOWN',NULL)",
                   (ref,json.dumps(payload,sort_keys=True)))
    reply = simulator.submit(payload)
    if type(reply.get('status')) is not int or reply['status'] != 0:
        raise ValueError("Check ambiguous response")
    ident = str(reply['data'])
    if not ident.isascii() or not ident.isdigit() or int(ident) <= 0:
        raise ValueError('Invalid exchange id')
    with db:
        result = db.execute("UPDATE intents SET state='OPEN',exchange_id=? WHERE ref=? AND state='UNKNOWN'",
                            (ident,ref))
        if result.rowcount != 1:
            raise ValueError('Concurrent recovery')
    return ident
