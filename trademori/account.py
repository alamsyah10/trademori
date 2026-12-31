"""Opt-in CLI only. No order endpoint, redirects, config file or HTTP route."""
import argparse
from getpass import getpass, GetPassWarning
import hashlib
import hmac
from http.client import HTTPSConnection
import json
import time
import warnings

from .feed import public
from .model import number


def get(resource, key, secret):
    path = {"assets": "/v1/account/assets", "orders": "/v1/activeOrders",
            "fills": "/v1/latestExecutions"}[resource]
    query = "" if resource == "assets" else "?symbol=BTC&page=1&count=100"
    if not key or not secret or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Invalid credentials")
    stamp = str(time.time_ns()//1000000)
    signature = hmac.new(secret.encode(), (stamp+"GET"+path).encode(), hashlib.sha256).hexdigest()
    conn = HTTPSConnection("api.coin.z.com", timeout=8)
    try:
        conn.request("GET", "/private"+path+query, headers={
            "API-KEY": key, "API-TIMESTAMP": stamp, "API-SIGN": signature})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        raw = response.read(1000001)
        if len(raw) > 1000000:
            raise ValueError
        data = json.loads(raw)
        if data["status"] != 0:
            raise ValueError
        return data["data"]
    except Exception:
        raise RuntimeError("GMO read failed. Check permissions, clock and connectivity.") from None
    finally:
        conn.close()


def reconcile(assets, orders, fills, jpy, btc):
    balances = {}
    for row in assets:
        symbol = row["symbol"]
        if symbol in ("JPY", "BTC"):
            if symbol in balances:
                raise ValueError("Duplicate asset")
            balances[symbol] = number(row["available"])
    problems = []
    for symbol, expected in (("JPY", jpy), ("BTC", btc)):
        if balances.get(symbol) != expected:
            problems.append(symbol + " unavailable or different")
    active, recent = orders["list"], fills["list"]
    if not isinstance(active, list) or not isinstance(recent, list):
        raise ValueError("Invalid page")
    if active:
        problems.append("Active spot BTC orders")
    if len(recent) >= 100:
        problems.append("Execution page full, history may be truncated")
    ids = set()
    for fill in recent:
        if fill["symbol"] != "BTC" or fill["executionId"] in ids:
            raise ValueError("Unexpected execution")
        ids.add(fill["executionId"])
    return dict(available=balances, active_first_page=len(active),
                recent_first_page=len(recent), differences=problems)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--jpy", required=True, type=number)
    p.add_argument("--btc", required=True, type=number)
    a = p.parse_args()
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        key, secret = getpass("GMO read-only key: "), getpass("Secret: ")
    rows = []
    for resource in ("assets", "orders", "fills"):
        rows.append(get(resource, key, secret))
        time.sleep(.5)
    result = reconcile(*rows, a.jpy, a.btc)
    result["spot_rules"], = [r for r in public("symbols") if r["symbol"] == "BTC"]
    print(json.dumps(result, default=str))
    return int(bool(result["differences"]))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit("Account check incomplete. Check read permissions, terminal, clock and network.") from None
