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


def reconcile(db, ref, snapshot, fills):
    """Replay a complete simulated execution history for one acknowledged order."""
    from .model import D, ZERO
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload,exchange_id,state FROM intents WHERE ref=?", (ref,)).fetchone()
        if not row or not row[1]:
            raise ValueError("Unknown order identity. Manual investigation required.")
        raw, ident, old = row
        request = json.loads(raw)
        if (str(snapshot['orderId']) != ident or
                any(snapshot[k] != request[k] for k in ('symbol','side','executionType')) or
                any(number(snapshot[k]) != D(request[k]) for k in ('price','size'))):
            raise ValueError("Order mismatch")
        total = amount = fees = ZERO
        seen = set()
        for f in fills:
            key = str(f['executionId'])
            if (not key.isascii() or not key.isdigit() or int(key) <= 0 or key in seen or
                    str(f['orderId']) != ident or f['symbol'] != 'BTC' or f['side'] != request['side']):
                raise ValueError("Execution identity mismatch")
            seen.add(key)
            p,q,c = number(f['price'],'0.00000001'),number(f['size'],'0.00000001'),number(f['fee'],'-1e12')
            buy = request['side'] == 'BUY'
            if (p > D(request['price']) if buy else p < D(request['price'])) or abs(c) > p*q:
                raise ValueError("Execution price or fee invalid")
            db.execute("INSERT OR IGNORE INTO executions VALUES(?,?,?,?,?)",(key,ref,str(p),str(q),str(c)))
            prior = db.execute("SELECT ref,price,size,fee FROM executions WHERE execution_id=?",(key,)).fetchone()
            if prior[0] != ref or tuple(map(D,prior[1:])) != (p,q,c):
                raise ValueError("Conflicting fill")
            total += q
            amount += p*q
            fees += c
        saved = {x[0] for x in db.execute("SELECT execution_id FROM executions WHERE ref=?",(ref,))}
        size = D(request['size'])
        if saved != seen or total != number(snapshot['executedSize']) or total > size:
            raise ValueError("Incomplete execution history")
        status = snapshot['status']
        if status == 'EXECUTED' and total == size:
            state = 'FILLED'
        elif status == 'CANCELED' and total < size:
            state = 'CANCELED'
        elif status == 'ORDERED' and total < size:
            state = 'PARTIAL' if total else 'OPEN'
        else:
            raise ValueError("Invalid order status")
        if old in ('FILLED','CANCELED') and state != old:
            raise ValueError("Terminal order changed")
        db.execute("UPDATE intents SET state=? WHERE ref=?",(state,ref))
        sign = 1 if request['side']=='BUY' else -1
        return dict(state=state, filled=total, unfilled=size-total,
                    btc_delta=sign*total, jpy_delta=-sign*amount-fees)


def check_balances(before, after, result):
    for symbol in ('JPY','BTC'):
        if number(after[symbol])-number(before[symbol]) != result[symbol.lower()+'_delta']:
            raise ValueError("Balance mismatch: "+symbol)
    return True


if __name__ == '__main__':
    # Do not accept keys or order requests from command line or environment.
    print(json.dumps(dict(live=False, submission='LOCKED', transport='offline')))
