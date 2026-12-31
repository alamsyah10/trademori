"""Local paper journal. Only the dashboard server writes to a given database."""
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from .model import JST
from .paper import Session


MIGRATIONS = ("001_paper.sql", "002_risk.sql", "003_shadow.sql")


def timestamp(at: datetime) -> str:
    # Session and market times are naive JST internally.
    return at.replace(tzinfo=JST).isoformat()


class Journal:
    def __init__(self, path: Path):
        self.path = path.resolve()

    @contextmanager
    def _connect(self, *, readonly=False):
        # A connection per transaction keeps the HTTP and worker threads separate.
        mode = "ro" if readonly else "rw"
        db = sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=3)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def initialize(self, at: datetime):
        """Run once after binding the server port, before accepting any requests."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)
        with self._connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= len(MIGRATIONS):
                raise RuntimeError(f"Unsupported Trademori schema version {version}")
            for i, name in enumerate(MIGRATIONS[version:], version + 1):
                sql = (Path(__file__).parent / "migrations" / name).read_text(encoding="utf-8")
                # executescript commits any earlier transaction before running.
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {i};\nCOMMIT;")
            self._interrupt_previous_runs(db, at)

    @staticmethod
    def _interrupt_previous_runs(db, at):
        # A restart is an observation, never an execution or an inferred exit time.
        reason = "Server dimulai ulang. Sesi sebelumnya tidak dilanjutkan."
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            INSERT INTO session_events(session_id, sequence, created_at, event_type, message)
            SELECT s.id, COALESCE(MAX(e.sequence), 0) + 1, ?, 'restart', ?
            FROM sessions s LEFT JOIN session_events e ON e.session_id = s.id
            WHERE s.status = 'running' GROUP BY s.id
        """, (timestamp(at), reason))
        db.execute("UPDATE trades SET status = 'unresolved' WHERE status = 'open'")
        db.execute("""
            UPDATE sessions SET end_reason = ?, status = CASE WHEN EXISTS (
                SELECT 1 FROM trades WHERE session_id = sessions.id AND status = 'unresolved'
            ) THEN 'unresolved' ELSE 'interrupted' END
            WHERE status = 'running'
        """, (reason,))

    def halted(self):
        from .risk import halted
        with self._connect(readonly=True) as db:
            return halted(db)

    def check_entry(self, at, ask, bid):
        from .risk import guard
        with self._connect(readonly=True) as db:
            guard(db, at, ask, bid)

    def save(self, session: Session):
        """Commit state and events together. Do not write on unchanged quote polls."""
        if session.saved_events == len(session.events):
            return
        sid = session.journal_id
        end_time, _, reason = session.events[-1]
        balance = None
        if session.status in ("completed", "stopped"):
            net = session.trade["net"] if session.trade else 0
            balance = str(session.cfg.capital + net)

        config = dict(asdict(session.cfg), params=session.strategy.params, warmup=session.strategy.warmup)
        with self._connect() as db:
            if not session.saved_events and session.active and len(session.events) == 1:
                from .risk import guard
                db.execute("BEGIN IMMEDIATE")
                guard(db, session.events[0][0])
            db.execute("""
                INSERT INTO sessions(id, strategy_name, strategy_config, initial_balance,
                    created_at, window_start, window_end, status, ended_at, end_reason, final_balance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET status = excluded.status, strategy_config = excluded.strategy_config,
                    ended_at = excluded.ended_at, end_reason = excluded.end_reason,
                    final_balance = excluded.final_balance
            """, (sid, session.strategy.name, json.dumps(config, default=str), str(session.cfg.capital),
                  timestamp(session.events[0][0]), timestamp(session.start), timestamp(session.end),
                  session.status, None if session.active else timestamp(end_time),
                  None if session.active else reason, balance))
            pos = session.entry_position or session.pos
            if pos:
                trade = session.trade
                state = "closed" if trade else ("open" if session.active else "unresolved")
                exit_fields = (
                    timestamp(end_time), str(trade["exit"]), str(trade["fees"]),
                    str(trade["net"]), trade["reason"]
                ) if trade else (None,) * 5
                db.execute("""
                    INSERT INTO trades(session_id, status, entry_at, entry_price, quantity,
                        stop_price, target_price, planned_loss, exit_at, exit_price,
                        fees, net_pnl, exit_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET status = excluded.status,
                        exit_at = excluded.exit_at, exit_price = excluded.exit_price,
                        fees = excluded.fees, net_pnl = excluded.net_pnl, exit_reason = excluded.exit_reason
                """, (sid, state, timestamp(pos.time), str(pos.entry), str(pos.units),
                      str(pos.stop), str(pos.target), str(pos.planned_loss), *exit_fields))
                from .shadow import record
                record(db, session)
            db.executemany("""
                INSERT INTO session_events(session_id, sequence, created_at, event_type, message)
                VALUES (?, ?, ?, ?, ?)
            """, ((sid, n, timestamp(at), kind, message)
                  for n, (at, kind, message) in enumerate(
                      session.events[session.saved_events:], session.saved_events + 1)))
        session.saved_events = len(session.events)

    @contextmanager
    def snapshot(self):
        """Keep related journal reads consistent without taking the worker lock."""
        with self._connect(readonly=True) as db:
            db.execute("BEGIN")
            yield db

    def recent(self, limit=20):
        with self._connect(readonly=True) as db:
            rows = db.execute("""
                SELECT s.id, s.created_at, s.status, s.initial_balance, s.final_balance,
                       t.status AS trade_status, t.net_pnl, s.end_reason, s.strategy_name, s.strategy_config
                FROM sessions s LEFT JOIN trades t ON t.session_id = s.id
                ORDER BY s.rowid DESC LIMIT ?
            """, (limit,))
            return [dict(row) for row in rows]
