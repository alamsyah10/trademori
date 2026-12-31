"""Read-only views over the paper journal. Dates are session start dates in JST."""
import csv
from datetime import date
from decimal import Decimal
from io import StringIO
import json

from .strategy import REGISTRY

STATUSES = ("running", "completed", "stopped", "interrupted", "unresolved")
PAGE_SIZE = 20
SOURCE = " FROM sessions s LEFT JOIN trades t ON t.session_id = s.id "
COLUMNS = """
    s.id, s.created_at, s.strategy_name, s.status, s.initial_balance, s.final_balance,
    s.ended_at, s.end_reason, t.status AS trade_status, t.entry_at, t.entry_price,
    t.quantity, t.exit_at, t.exit_price, t.fees, t.net_pnl, t.exit_reason
"""


def filters(start="", end="", status="", strategy=""):
    clauses, args = [], []
    for day, op in ((start, ">="), (end, "<=")):
        if day:
            try:
                if date.fromisoformat(day).isoformat() != day:
                    raise ValueError
            except ValueError:
                raise ValueError("Gunakan tanggal yang valid dalam format YYYY-MM-DD.") from None
            clauses.append(f"substr(s.created_at, 1, 10) {op} ?")
            args.append(day)
    if start and end and start > end:
        raise ValueError("Tanggal awal melewati tanggal akhir.")
    if status:
        if status not in STATUSES:
            raise ValueError("Status sesi tidak dikenal.")
        clauses.append("s.status = ?")
        args.append(status)
    if strategy:
        if strategy != "adaptive" and strategy not in REGISTRY:
            raise ValueError("Strategi tidak dikenal.")
        clauses.append("s.strategy_name = ?")
        args.append(strategy)
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), args


def summarize(rows):
    """One point per final exit, in realization order. Missing results stay unknown."""
    total = wins = losses = unresolved = 0
    gains = gross_loss = Decimal(0)
    curve = []
    for row in rows:
        total += 1
        unresolved += row["status"] == "unresolved"
        if row["trade_status"] != "closed":
            continue
        net = Decimal(row["net_pnl"])
        if net > 0:
            wins += 1
            gains += net
        elif net < 0:
            losses += 1
            gross_loss -= net
        curve.append({"at": row["exit_at"], "pnl": str(gains - gross_loss)})
    closed = len(curve)
    return dict(total=total, unresolved=unresolved, closed=closed, wins=wins, losses=losses,
                flat=closed - wins - losses, net_pnl=curve[-1]["pnl"] if closed else None,
                win_rate=str(Decimal(wins) * 100 / closed) if closed else None,
                profit_factor=str(gains / gross_loss) if gross_loss else None,
                avg_win=str(gains / wins) if wins else None,
                avg_loss=str(-gross_loss / losses) if losses else None, curve=curve)


def sessions(db, *, page=1, **criteria):
    where, args = filters(**criteria)
    # The summary and page share a read transaction, even if the worker saves an exit.
    stats = summarize(db.execute("""
        SELECT s.status, t.status AS trade_status, t.net_pnl, t.exit_at
    """ + SOURCE + where + " ORDER BY t.exit_at, s.rowid", args))
    pages = max(1, (stats["total"] + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(1, min(page, pages))
    rows = db.execute("SELECT " + COLUMNS + SOURCE + where +
                      " ORDER BY s.created_at DESC, s.rowid DESC LIMIT ? OFFSET ?",
                      [*args, PAGE_SIZE, (page - 1) * PAGE_SIZE])
    return dict(stats=stats, page=page, pages=pages, items=[dict(row) for row in rows])


def detail(db, session_id):
    session = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if session is None:
        return None
    trade = db.execute("SELECT * FROM trades WHERE session_id = ?", (session_id,)).fetchone()
    events = db.execute("""
        SELECT sequence, created_at, event_type, message FROM session_events
        WHERE session_id = ? ORDER BY sequence
    """, (session_id,))
    result = dict(session)
    result["strategy_config"] = json.loads(result["strategy_config"])
    result["trade"] = dict(trade) if trade else None
    result["events"] = [dict(row) for row in events]
    return result


def export_csv(db, **criteria):
    """Export every matching session, including those with no trade."""
    where, args = filters(**criteria)
    rows = db.execute("SELECT " + COLUMNS + ", s.strategy_config" + SOURCE + where +
                      " ORDER BY s.created_at DESC, s.rowid DESC", args)
    output = StringIO(newline="")
    writer = csv.writer(output)
    names = [col[0] for col in rows.description]
    writer.writerow(names)
    for row in rows:
        values = list(row)
        for i, name in enumerate(names):
            if name in ("end_reason", "exit_reason", "strategy_name"):
                value = values[i]
                if value and value.lstrip().startswith(("=", "+", "-", "@")):
                    values[i] = "'" + value
        writer.writerow(values)
    return output.getvalue().encode("utf-8-sig")
