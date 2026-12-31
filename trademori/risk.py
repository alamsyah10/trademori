"""Persistent paper-only limits, in JPY, across sessions on one installation."""
from datetime import datetime, timedelta
from decimal import Decimal as D


def halted(db):
    row = db.execute("SELECT action FROM risk_events WHERE action!='review' ORDER BY id DESC LIMIT 1").fetchone()
    return bool(row and row[0] == "halt")


def evaluate(db, at):
    today = at.date()
    monday = today - timedelta(days=today.weekday())
    day = week = peak = pnl = D(0)
    streak = entries = 0
    reasons = []
    pending = []
    for sid, state, entry, end, net, reviewed in db.execute("""
            SELECT session_id,status,entry_at,exit_at,net_pnl,
                   EXISTS(SELECT 1 FROM risk_events r WHERE r.session_id=t.session_id AND action='review')
            FROM trades t ORDER BY exit_at,session_id"""):
        entries += entry[:10] == str(today)
        if state != "closed":
            if not reviewed:
                pending.append(sid)
            continue
        when = datetime.fromisoformat(end).replace(tzinfo=None)
        if when > at:
            reasons.append("Waktu jurnal mendahului jam sistem")
        n = D(net)
        pnl += n
        peak = max(peak, pnl)
        if when.date() >= monday:
            week += n
        if when.date() == today:
            day += n
        streak = streak+1 if n < 0 else 0
        if n < 0 and at-when < timedelta(minutes=30):
            reasons.append("Cooldown 30 menit")
    for blocked, reason in [(halted(db), "Halt manual"), (pending, "Posisi belum ditinjau"),
                            (day <= -75, "Batas rugi harian"), (week <= -150, "Batas rugi mingguan"),
                            (entries >= 3, "Batas 3 entry per hari"), (peak-pnl >= 250, "Drawdown 250 JPY"),
                            (streak >= 3 and at-when < timedelta(days=1), "Tiga kerugian beruntun")]:
        if blocked:
            reasons.append(reason)
    return dict(day=day, week=week, drawdown=peak-pnl, streak=streak, entries=entries,
                pending=pending, reasons=list(dict.fromkeys(reasons)))


def guard(db, at, ask=None, bid=None):
    reasons = evaluate(db, at)["reasons"]
    if ask is not None and not 0 < bid <= ask <= bid*D("1.003"):
        reasons.append("Spread di luar batas 0,3%")
    if reasons:
        raise ValueError("Entry diblokir. " + ", ".join(reasons))


def change(db, at, action, note, sid=None):
    if not note or not note.strip() or len(note) > 240:
        raise ValueError("Catatan wajib, maksimal 240 karakter")
    if action == "review":
        if not db.execute("SELECT 1 FROM trades WHERE session_id=? AND status='unresolved'", (sid,)).fetchone():
            raise ValueError("Pilih sesi unresolved")
    elif sid is not None or action not in ("halt", "resume"):
        raise ValueError("Invalid action")
    if action == "resume" and db.execute("SELECT 1 FROM sessions WHERE status='running'").fetchone():
        raise ValueError("Tunggu sesi berhenti")
    db.execute("INSERT INTO risk_events(at,action,session_id,note) VALUES (?,?,?,?)",
               (at.isoformat()+"+09:00", action, sid, note))


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    from .market import now
    from .storage import Journal
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["status", "halt", "resume", "review"])
    p.add_argument("--note")
    p.add_argument("--session")
    a = p.parse_args()
    journal = Journal(Path(__file__).resolve().parents[1]/"data/trademori.db")
    with journal._connect(readonly=a.action == "status") as conn:
        if a.action != "status":
            conn.execute("BEGIN IMMEDIATE")
            change(conn, now(), a.action, a.note, a.session)
        print(json.dumps(evaluate(conn, now()), default=str))
