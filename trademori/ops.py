"""Local recovery tools. Restore never replaces an existing journal."""
import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time

from .market import now
from .risk import evaluate
from .storage import Journal, MIGRATIONS

DEFAULT = Path(__file__).resolve().parents[1]/"data/trademori.db"


@contextmanager
def exclusive(path):
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield  # Closing the handle releases the OS lock even after a crash.


def verify(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if not 1 <= version <= len(MIGRATIONS):
        raise ValueError("Unsupported journal")
    for table in ["sessions", "trades", "session_events", "risk_events", "shadow_orders"][:version+2]:
        db.execute("SELECT 1 FROM "+table+" LIMIT 0")
    if db.execute("PRAGMA quick_check").fetchall()[0][0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite integrity error")
    return version


def copy_db(source, target):
    if any(Path(str(target)+suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise FileExistsError("Database sidecars present")
    with Journal(source)._connect(readonly=True) as src:
        verify(src)
        with target.open("xb"):
            pass
        try:
            with closing(sqlite3.connect(target)) as dst:
                src.backup(dst)
                verify(dst)
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def inspect(path):
    with Journal(path).snapshot() as db:
        version = verify(db)
        if version != len(MIGRATIONS):
            raise ValueError("Start the new server to migrate first")
        risk = evaluate(db, now())
        running = [r[0] for r in db.execute("SELECT id FROM sessions WHERE status='running'")]
        residual = []
        for sid, bought, sold in db.execute("""
                SELECT b.session_id,b.filled,s.filled FROM shadow_orders b
                LEFT JOIN shadow_orders s ON b.session_id=s.session_id AND s.side='SELL'
                WHERE b.side='BUY'"""):
            from decimal import Decimal
            if Decimal(bought) != Decimal(sold or "0"):
                residual.append(sid)
        return dict(schema=version, running=running, risk=risk, shadow_residual=residual,
                    attention=bool(risk["reasons"] or residual))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["backup", "restore", "check", "watch"])
    p.add_argument("file", nargs="?", type=Path)
    a = p.parse_args()
    if a.action in ("backup", "restore"):
        if not a.file:
            p.error("Provide a file")
        if a.action == "backup":
            copy_db(DEFAULT, a.file)
        else:
            with exclusive(DEFAULT):
                copy_db(a.file, DEFAULT)
        print("Verified SQLite copy")
        return 0
    previous = None
    while True:
        result = inspect(DEFAULT)
        if result != previous:
            print(("\a" if result["attention"] else "")+json.dumps(result, default=str), flush=True)
            previous = result
        if a.action == "check":
            return int(result["attention"])
        time.sleep(15)


if __name__ == "__main__":
    raise SystemExit(main())
