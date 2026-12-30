"""Exercise the deployed dashboard after CI recreates its seeded container."""
import csv
from io import StringIO
import json
import re
from urllib.request import Request, urlopen


def check(base="http://127.0.0.1:8765"):
    def get(path, token=None):
        headers = {"X-Session": token} if token else {}
        with urlopen(Request(base + path, headers=headers), timeout=5) as response:
            return response.read().decode("utf-8-sig")

    html = get("/")
    assert 'id="archivetab"' in html and 'src="/journal.js"' in html
    assert get("/journal.js").strip()
    token = re.search(r'<meta name="token" content="([^"]+)">', html)[1]
    assert 'id="strategy"' in html and 'id="strategyFilter"' in html
    assert 'id="checkws"' in html and 'id="feedDetail"' in html
    choices = json.loads(get("/api/strategies", token))
    assert {s["name"] for s in choices} == {
        "opening_range_breakout", "ema_crossover", "rsi_reversion", "bollinger_bands"
    }
    query = "?status=stopped&strategy=ema_crossover"
    page = json.loads(get("/api/sessions" + query, token))
    session = page["items"][0]
    assert session["trade_status"] is None and session["net_pnl"] is None
    assert session["final_balance"] == session["initial_balance"]
    detail = json.loads(get("/api/sessions/" + session["id"], token))
    assert detail["strategy_config"]["params"] == {"fast": 4, "slow": 10}
    assert [e["event_type"] for e in detail["events"]] == ["start", "stopped"]
    rows = csv.DictReader(StringIO(get("/api/sessions.csv" + query, token)))
    assert next(rows)["id"] == session["id"]


if __name__ == "__main__":
    check()
