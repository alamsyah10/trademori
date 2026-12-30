# Market feed design

[Project overview](../README.md#architecture) · [Database](DATABASE.md) ·
[GMO Coin API (English)](https://api.coin.z.com/docs/en/) ·
[GMO Coin API (Japanese)](https://api.coin.z.com/docs/)

Trademori v0.4.2 uses the public **BTC spot order book**, not the margin
symbol `BTC_JPY`. It requires no exchange account, API keys or order calls.
The previous ticker's timestamp describes the last executed trade; treating it
as the feed delivery time could falsely trigger a reconnect. The documented
order book snapshot timestamp describes book delivery instead.

```mermaid
flowchart TD
    GMO["GMO Coin WebSocket"] --> Stream["OrderBookFeed"]
    Stream --> Worker["Paper worker · 1s"]
    REST["GMO Coin REST"] --> Gate["Shared REST gate and candle cache"]
    Gate --> Worker
    Gate --> Backtest["Historical backtest"]
    Worker --> Journal["SQLite events"]
    Worker --> Dashboard["Dashboard · 3s"]
```

## Data sources

| Data | Transport | When fetched |
| --- | --- | --- |
| BTC best bid and ask | WebSocket orderbooks snapshots | One subscription while a session is active |
| Five-minute candles | REST klines | When a decision needs a newly closed candle, including warmup |
| Market OPEN status | REST status | Before a virtual entry |
| Historical candles | REST klines | Backtest, with reusable past-day cache |
| Diagnostics | Separate REST and WebSocket checks | Explicit user request |

Public WebSocket endpoint: `wss://api.coin.z.com/ws/public/v1`.
Subscription: `{"command":"subscribe","channel":"orderbooks","symbol":"BTC"}`.

Each message is a full order book snapshot. The parser validates both nonempty
sides and positive prices and sizes, takes the lowest ask and highest bid, and
rejects crossed books. It requires a timezone-aware timestamp, converted to JST.
The worker samples the latest validated best prices approximately once per
second. Browser polling only reads local state every three seconds. This is
not exchange execution, full depth fill modeling, or a guarantee that each
intrasecond price move is simulated.

## Transport versus freshness

| Measure | What it tells us |
| --- | --- |
| Connected / reconnecting | State of the WebSocket transport |
| Frame age | Time since the last matching order book message, even if repeated or invalid |
| Snapshot age | Local wall clock minus last accepted exchange snapshot timestamp |
| Quote age | Monotonic time since last accepted snapshot receipt |
| Valid / stale / invalid | Whether best bid/ask can support a simulated decision |

Both snapshot and receipt age must be at most 15 seconds, with a future timestamp
tolerance of three seconds. New timestamps refresh freshness even when prices
are unchanged. An identical repeated timestamp increments a duplicate counter
and refreshes frame age, but never extends executable quote freshness.
Out-of-order snapshots are ignored; malformed, empty, crossed or conflicting
snapshots revoke the currently executable quote. A future or too-old newer
timestamp is also rejected. Fresh snapshots after a quote gap cannot conceal
the gap from the worker: a generation counter changes when continuity is lost.

A stale or invalid book does not itself close the socket. It stops simulated
executions until a new valid snapshot arrives. The reader reconnects on socket or
handshake failures, subscription rejection, or after 60 seconds without a
matching book message. WebSocket control ping/pong is handled by the library
(client ping every 20 seconds, timeout 10 seconds). No REST polling fallback is
used. Reconnect delay grows from 2 to 60 seconds plus small jitter; a rejected
subscription or HTTP 429 handshake starts with at least 10 seconds. Backoff
resets after 60 seconds of continuously fresh data. An in-process connection
lease and 1.1-second subscription pacing also cover successive sessions and
dashboard diagnostics.

```mermaid
stateDiagram-v2
    [*] --> Connecting
    Connecting --> Connected: Handshake
    Connecting --> Reconnecting: Failure
    Connected --> Reconnecting: Socket failure or 60s silence
    Reconnecting --> Connecting: Backoff
    Connected --> Idle: Stop
    Reconnecting --> Idle: Stop
```

## REST budget and cache

A single gate serializes REST requests in the application process, with at least
1.1 seconds between request starts. HTTP 429 and GMO error `ERR-5003` trigger a
shared cooldown, escalating from 5 to 60 seconds including bounded jitter; a
longer server Retry-After takes precedence. During cooldown no new REST traffic
is sent by that process. Successful requests reset the escalation.
Other transient REST failures retain a bounded retry. Exchange limits can change
and apply across other clients on the same IP.

The candle cache is in memory, coalesces concurrent fetches, and keeps up to
180 old exchange days. The exchange day rolls over at 06:00 JST; an additional
minute is allowed before a day enters the long-lived cache. The current day is
shared for two seconds. Errors are not cached. Signal evaluation still requires
consecutive positive-volume closed candles and ignores future rows.

## Paper safety

Before entry, a session may recover within 120 seconds, subject to the existing
45-second decision deadline. A missed signal is never replayed. With an open
position, stale or unavailable quotes, a generation change, or a worker gap
longer than 15 seconds leave the position unresolved without a synthetic exit.
Manual stop requires a fresh bid from the same generation. The server never
resumes a position after restart. There is no exchange-side stop protection.

The dashboard shows transport, quote status, both data ages, reconnect and
failure counts. At termination the session's detailed feed statistics are frozen
in memory. A compact `feed_summary` event is saved before the terminal event in
SQLite and remains visible in session history after restart. This is compatible
with existing databases; abrupt termination can prevent a final summary.

## Diagnostics and verification

- **Cek REST GMO Coin** / `--check`: market status, ticker response (reports
  last execution age, not transport health), and historical candle endpoint.
- **Cek WebSocket (20 dtk)** / `--check-ws`: samples a managed order book
  connection for 20 seconds. A pass requires a fresh final quote, at least two
  distinct accepted snapshots, no disconnect, invalid/rejected snapshot or
  price continuity gap during the sample. The result contains transport and
  quote states, age, counters and the last safe error category. This is a short
  observation, not a guarantee of future uptime.

The server blocks starting a session or a concurrent WebSocket diagnostic while
a diagnostic is running. The CLI is a separate process; run it only while
the dashboard has no active session or diagnostic.

Unit tests use fake clocks and prices for repeated timestamps, malformed and
out-of-order snapshots, stale data, actual silence, generation changes and
session safety. A local loopback WebSocket server exercises subscription,
disconnection, reconnect and shutdown with real WebSocket protocol traffic.
CI does not require exchange connectivity. No dependency or database migration
was introduced for v0.4.2.
