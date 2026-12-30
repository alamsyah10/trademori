# Market feed design

[Project overview](../README.md#architecture) · [Database](DATABASE.md) · [GMO Coin API](https://api.coin.z.com/docs/en/)

Trademori v0.4.1 uses public BTC/JPY spot market data. It has no exchange account,
API keys, real orders, or private API calls. WebSocket reduces the recurring REST
load during paper trading.

```mermaid
flowchart TD
    GMO["GMO Coin WebSocket"] --> Stream["TickerFeed"]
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
| BTC bid / ask | WebSocket ticker | One subscription while a session is active |
| Five-minute candles | REST klines | When a decision needs a newly closed candle, including warmup |
| Market OPEN status | REST status | Before a virtual entry |
| Historical candles | REST klines | Backtest, with reusable past-day cache |
| Diagnostic price, status, candles | REST | Explicit user request |

Public WebSocket endpoint: `wss://api.coin.z.com/ws/public/v1`.
Subscription: `{"command":"subscribe","channel":"ticker","symbol":"BTC"}`.

The worker samples the latest validated ticker approximately once per second.
Browser polling is independent and only reads local state, approximately every
three seconds. The ticker is a sampled feed, not an order-book reconstruction or
a guarantee that every intrasecond price move is simulated.

## REST budget

A single gate serializes REST requests in the application process, with at least
1.1 seconds between request starts. HTTP 429 and GMO application error
`ERR-5003` trigger a shared cooldown (5, 10, 20, 40, up to 60 seconds including bounded
jitter; a longer server Retry-After takes precedence). During cooldown no new
REST traffic is sent by that process. Successful requests reset the escalation.
Other transient REST failures retain a bounded retry. Exchange limits can change
and apply across other clients on the same IP; the gate does not guarantee that
rate limits can never occur. A separate CLI process or Docker instance has its
own gate and should not be used to spam diagnostics.

The candle cache is in memory, coalesces concurrent fetches, and keeps up to
180 old exchange days. The exchange day rolls over at 06:00 JST; an additional
minute is allowed before a day enters the long-lived cache. The current day is
only shared for two seconds. Errors are not cached. Signal evaluation still
requires consecutive positive-volume closed candles and ignores future rows.
Restarting the process clears the market cache; the SQLite paper journal persists.

## Connection lifecycle

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Connecting: Start session
    Connecting --> Live: Valid fresh ticker
    Connecting --> Reconnecting: Failure
    Live --> Reconnecting: Disconnect or stale ticker
    Reconnecting --> Live: Fresh ticker
    Reconnecting --> Idle: Session ends
    Live --> Idle: Session ends
    Connecting --> Idle: Session ends
```

The connector handles WebSocket control ping/pong and uses a bounded
exponential reconnect delay (2–60 seconds, plus jitter). It rejects invalid
prices and timestamps, and duplicate or out-of-order messages cannot renew
freshness. Data older than 15 seconds or more than three seconds in the future
is invalid. Long reception gaps or disconnects change the connection generation,
even if a new quote arrives before the worker's next tick.

An unavailable ticker never falls back to repeated REST ticker calls in the
server worker. Before entry, the session may recover within 120 seconds,
subject to the existing signal deadline. A missed signal is never replayed.
With an open position, data loss, a known generation change, or a worker gap
longer than 15 seconds leaves the trade unresolved without a synthetic exit.
Manual stop requires a fresh bid from the same generation. A server restart
does not resume a position.

The dashboard shows state, age since the last accepted ticker receipt and
reconnect count during a session. Transport connectivity does not guarantee
market availability (REST OPEN is checked before entry only). There is no
exchange-side stop protection. Advanced gap reconciliation is deferred to a
later version; prices during a gap are not inferred.

## Offline verification

Unit tests use fake prices and clocks for pacing, cooldown, cache, invalid
ticks, generation changes, recovery and manual exit. A local loopback
WebSocket server exercises real subscription and reconnect behavior.
CI does not depend on the exchange being online. For a live manual check use
**Simulasi langsung**, observe the feed line, then stop the session.
