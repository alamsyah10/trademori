"""Local research jobs and read-only browsing of existing experiments."""
from contextlib import closing
from datetime import date, timedelta
import json
import sqlite3
import subprocess
import sys
from threading import Lock, Thread

from . import market, research
from .model import number

_lock = Lock()
_state = {"status": "idle"}


def catalog(ident=None):
    path = research.DATA/"research.db"
    empty = dict(items=[], rules=[], last=None)
    if not path.exists():
        if ident is not None:
            raise ValueError("Eksperimen tidak ditemukan")
        return empty
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        if ident is not None:
            if type(ident) is not int or not 0 < ident < 2**63:
                raise ValueError("ID tidak valid")
            row = db.execute("SELECT report FROM experiments WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ValueError("Eksperimen tidak ditemukan")
            return dict(json.loads(row[0]), id=ident)
        items = [dict(id=i, at=t) for i,t in db.execute("SELECT id,at FROM experiments ORDER BY id DESC")]
        rules = []
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_rules'").fetchone():
            rules = [dict(id=i, at=t, **json.loads(raw)) for i,t,raw in
                     db.execute("SELECT id,at,payload FROM market_rules ORDER BY id DESC")]
        last = db.execute("SELECT MAX(day) FROM candles").fetchone()[0]
        return dict(items=items, rules=rules, last=last)


def command(data):
    action = data.get("action")
    if action not in ("fetch","audit","run","rules-fetch","bench"):
        raise ValueError("Aksi riset tidak dikenal")
    args = [sys.executable, "-m", "trademori.research", action]
    if action == "rules-fetch":
        return args
    def integer(key, lo, hi):
        v = data.get(key)
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError(f"{key} harus berupa bilangan bulat {lo}–{hi}")
        return v
    hours = data.get("hours")
    if (not isinstance(hours,list) or not 1 <= len(hours) <= 3 or
            any(type(h) is not int or not 6 <= h <= 22 for h in hours) or len(set(hours)) != len(hours)):
        raise ValueError("Pilih 1–3 jam berbeda antara 06 dan 22 JST")
    days = integer("days",1,730)
    end = date.fromisoformat(str(data.get("end")))
    if (end >= market.exchange_day(market.now()-timedelta(minutes=1)) or
            end < date(2021,4,15)+timedelta(days=days-1+int(min(hours)<11))):
        raise ValueError("Gunakan hari bursa lengkap sejak 15 April 2021")
    args += ["--days",str(days),"--end",str(end),"--hours",*map(str,hours)]
    if action not in ("run","bench"):
        return args
    train, test, reserve = integer("train",10,365), integer("test",7,180), integer("reserve",0,365)
    if action == "bench":
        mode = data.get("mode","adaptive")
        duration = integer("duration",2,8)
        if mode not in ("adaptive","vwap","pullback","breakout") or duration not in (2,4,8) or reserve >= days:
            raise ValueError("Mode, durasi atau cadangan tidak valid")
        args += ["--mode",mode,"--duration",str(duration)]
    elif train+test+reserve > days:
        raise ValueError("Rentang lebih pendek dari latihan + uji + cadangan")
    args += ["--train",str(train),"--test",str(test),"--reserve",str(reserve),
             "--min-trades",str(integer("minimum",1,365))]
    for k in ("fee","slip","spread","capital"):
        val = number(data.get(k), "1" if k=="capital" else "0", "5000" if k=="capital" else "5")
        args.append("--"+k+"="+format(abs(val),"f"))
    if data.get("optimize") is True:
        args.append("--optimize")
    if data.get("exact") is True:
        args += ["--fee-rounding","exact"]
    if data.get("rules") is not None:
        args += ["--rules-id",str(integer("rules",1,2**63-1))]
    return args


def status():
    with _lock:
        return _state.copy()


def _work(args):
    try:
        job = subprocess.run(args, cwd=research.DATA.parent, capture_output=True, timeout=1800)
        if job.returncode:
            message = "Riset gagal. Periksa cache, rentang, snapshot atau koneksi. Jalankan ulang jika unduhan terputus."
            if b"Cache incomplete" in job.stderr:
                message = "Cache belum lengkap. Unduh rentang dengan jam yang sama dahulu."
            elif b"Tidak ada tanggal bersama" in job.stderr:
                message = "Tidak ada tanggal bersama. Kurangi durasi atau jumlah jam."
            elif b"Tidak ada fold" in job.stderr:
                message = "Tidak ada periode lengkap. Periksa hasil audit."
            result = dict(status="error", message=message)
        elif args[3] == "fetch":
            result = dict(status="done", message="Cache siap.")
        else:
            payload = json.loads(job.stdout)
            result = dict(status="done", message="Selesai.", action=args[3])
            if args[3] == "bench":
                result["bench"] = payload
            elif args[3] == "audit":
                result["audit"] = payload["results"]
            else:
                result["id"] = payload["id"]
    except Exception:
        result = dict(status="error", message="Proses riset gagal atau melewati batas 30 menit.")
    with _lock:
        _state.clear()
        _state.update(result)


def start(data):
    args = command(data)
    with _lock:
        if _state["status"] == "running":
            raise ValueError("Masih ada riset aktif")
        _state.clear()
        _state.update(status="running", action=args[3])
        try:
            Thread(target=_work, args=(args,), daemon=True).start()
        except RuntimeError:
            _state.update(status="error", message="Worker tidak tersedia")
            raise
        return _state.copy()
