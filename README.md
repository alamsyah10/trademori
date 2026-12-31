# Trademori

[Adaptive paper and research guide](docs/ADAPTIVE.md) · 0.9.9 · Exchange submission locked.

[![CI](https://github.com/alamsyah10/trademori/actions/workflows/ci.yml/badge.svg)](https://github.com/alamsyah10/trademori/actions/workflows/ci.yml)

A lightweight, local-first algorithmic trading research platform for backtesting, paper trading, and strategy evaluation.

Trademori is a Python research lab for BTC/JPY spot trading. It uses public GMO Coin market data, requires no exchange account or API keys, and uses a pinned WebSocket client for its public spot order book subscription. The dashboard is currently in Indonesian.

**Simulation only (v0.9.9). Trademori cannot place real orders.**

[Research Lab](docs/RESEARCH_LAB.md) supports local JSON reports, candle audits, cost assumptions and walk-forward evaluation.

## Features

- [v0.9 operations and research](docs/READINESS.md) including signal explanations, rolling validation, risk controls, depth simulation, optional read-only account checks and backup.

- [Four strategies](#strategy-selection) shared by historical and paper sessions.
- Historical backtesting using public candles, local CSV files, or synthetic demo data.
- [Side-by-side strategy comparison](docs/STRATEGY_COMPARISON.md) with common data coverage, cost stress, chronological halves and CSV export.
- Live paper trading via a public WebSocket order book, with a backend worker independent of the browser.
- Shared REST request pacing, rate-limit cooldown and in-memory candle caching.
- Risk-based position sizing, modeled fees and slippage, stop loss and take profit.
- Connection diagnostics, temporary pre-entry recovery, and unresolved-position handling.
- SQLite paper journal, session history, realized P&L chart and filtered CSV exports.
- Local execution with uv or Docker Compose.

## Quick start

Clone the repository:

```sh
git clone https://github.com/alamsyah10/trademori.git
cd trademori
```

### Docker (recommended)

Install Docker with Compose v2 and stop any previous local Trademori instance.

```sh
docker compose up -d --build
docker compose ps
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/).

```sh
docker compose logs -f
docker compose down
```

Stop the virtual session and export any CSV you want before rebuilding. Keep Docker and the computer awake during a run. The published port is loopback-only. Do not expose the dashboard to other hosts or untrusted containers. The health check verifies the HTTP server, journal access and worker heartbeat.

### Local execution with uv

```sh
uv run --no-project --python 3.12 --with-requirements requirements.txt python app.py
```

Python 3.11+ also works after installing `requirements.txt` in a virtual environment. Keep the terminal running. Stop the session before pressing Ctrl+C. If port 8765 is occupied, stop the previous instance.

## Architecture

The browser starts and stops paper sessions. A Python worker keeps the active
session running when the tab closes. Backtests and paper sessions share the
same signal and cost calculations, and use separate storage for journal and offline experiments.

```mermaid
flowchart TD
    UI["Browser dashboard"] --> API["Local HTTP server"]
    API -->|Run a test| BT["Backtest"]
    API -->|Start or stop| PS["Paper session"]
    Worker["Background worker"] -->|Update| PS
    BT --> Rules["Strategy and execution"]
    API -->|Read history| DB
    PS --> Rules
    BT -->|Historical candles| Data["Market data"]
    PS -->|Closed candles and entry status| Data
    PS -->|Bid and ask| WS["WebSocket order book"]
    Data --> REST["GMO Coin public REST"]
    WS --> GMO["GMO Coin public WebSocket"]
    PS -->|State changes| Journal["SQLite journal"]
    Journal --> DB[("trademori.db")]
```

The diagram shows the GMO Coin data path. CSV imports and synthetic backtests
also work offline. See the [database diagram and session lifecycle](docs/DATABASE.md)
for the records written at entry, exit and restart.

## Market data reliability

See [Market feed design](docs/MARKET_FEED.md) for WebSocket lifecycle, REST
request limits, freshness checks, and recovery behavior. The live dashboard
reads the worker's in-memory state; each browser refresh does not call GMO Coin.
The `--check` command probes REST. Use `--check-ws` or the dashboard's **Cek WebSocket (20 dtk)** button for a separate, bounded order book diagnostic before starting a session. Transport and quote freshness are monitored independently.

## Paper journal

Starting the server creates `data/trademori.db`. Docker stores it in the named volume
`trademori-data` at `/app/data`. A local Python run has its own database. Use the
same Compose project name to reuse the same volume. `docker compose down` keeps
the volume. **The `-v` option deletes it.** Export results from older versions
before upgrading. In-memory sessions from v0.1.x cannot be imported automatically.

To read the 20 newest sessions in reverse order, run the command for your setup.
Each line is a JSON object. An empty journal produces no lines.

```sh
# Docker
docker compose exec -T trademori python app.py --history
# Local
uv run --no-project --python 3.12 --with-requirements requirements.txt python app.py --history
```

Each session starts with a fresh virtual balance. Restarting the server keeps
the journal but ends the previous run. An open position is marked `unresolved`
and has no recorded sale or final balance.

### Session history and analytics

Open **Riwayat & Analitik** to see previous paper sessions, including those from
v0.2.0. No database migration is required. Select a date range, strategy or session status
and click **Terapkan**. Dates refer to the session creation time in JST, inclusive
of both endpoints. Click **Lihat** for settings, fills and the event timeline.
The journal is a snapshot. Click **Terapkan** again to refresh it. Opening the
tab does not stop the paper worker.

The table shows 20 sessions per page. The summary, chart and **Unduh CSV**
cover all matches. Only closed trades count towards realized P&L and win rate.
An em dash indicates a missing or undefined value. Each session has its own
starting capital, so cumulative P&L measures the sum of realized results in yen.
See [journal metrics and HTTP endpoints](docs/DATABASE.md#journal-analytics)
for definitions and edge cases.

Run one server per database. If a write fails, check disk space and permissions
before restarting. Pending changes can be lost on shutdown. See the
[storage and migration guide](docs/DATABASE.md#storage-and-migrations) before upgrading.

## Strategy selection

Choose **Strategi** under **Pengaturan sesi** before running a backtest or
starting a paper session. The result header identifies the settings used for
that run. Editing the form only changes the next run. A normal run uses one strategy.

| Strategy | Default inputs | Signal at the close of a five-minute candle |
| --- | --- | --- |
| Breakout 15 menit | First 3 candles | Close crosses above the initial high and volume beats the previous three-bar average |
| EMA Crossover | Fast 5, slow 10 | Fast EMA goes from at or below the slow EMA to above it |
| RSI Mean Reversion | Period 14, threshold 30 | Wilder RSI crosses from at or below the threshold to above it |
| Bollinger Bands | Period 20, deviation 2 | Close moves from strictly below the lower band to at or above it |

Breakout is the original default. The other three strategies use **60 consecutive
five-minute candles immediately before each session** to initialize their
indicators. For a 20:00 JST start, a CSV needs 60 rows from 15:00 through 19:55
and 24 rows from 20:00 through 21:55. Use positive volume throughout. GMO and
demo modes obtain the extra data automatically. A historical session with
incomplete warm-up is skipped. Paper mode uses the existing pre-entry recovery
rules and never fills a missed signal.

The earliest indicator signal is at the first session close. Breakout first
checks at the fourth close. All strategies stop looking after the 18th close.
Backtests enter at the next open. Paper sessions use the observed ask. The
same sizing, exit and fee rules apply across strategies.

EMA uses a simple mean seed and a smoothing factor of 2/(period + 1). RSI
uses the mean of the first period of changes, then Wilder smoothing. A flat
series has RSI 50. The lower band uses the rolling mean minus the specified
multiple of the population standard deviation. Each close is compared to its
own band. A fixed warm-up makes results reproducible but can differ from
charts seeded using a longer market history.

Historical and paper settings accept the following optional fields in
`POST /test` and `POST /start`. Omitting both selects Breakout.
Use the dashboard's session header for these requests and `GET /api/strategies`.

| `strategy` | `params` |
| --- | --- |
| `opening_range_breakout` | Empty object |
| `ema_crossover` | Integer `fast` (2–49) and `slow` (3–50), fast below slow |
| `rsi_reversion` | Integer `period` (2–50) and `threshold` (1–49) |
| `bollinger_bands` | Integer `period` (5–50), `deviation` (1–4 in 0.1 steps), deviation squared below period minus one |

The catalog returns field labels, bounds, defaults and warm-up requirements.
The server validates combinations. Unrecognized strategies or fields return
HTTP 400. The chart and journal describe simulations only. The original
90-day study below covers Breakout alone.

## Compare strategies

In **Uji historis**, set the data source, period, JST hour, initial capital, fee
and slippage, then click **Bandingkan semua strategi**. All four strategies use
their registered defaults and exactly the same eligible dates. This does not
use the edited strategy fields, optimize parameters, change paper settings or
write to SQLite. Market history is loaded once per comparison.

The dashboard shows realized net P&L, return, trades, win rate, profit factor,
expectancy, end-of-session drawdown, costs, rejected entries, no-signal sessions
and double-slippage stress. Two chronological halves are also rerun independently
with the same initial capital. The split is descriptive, not an out-of-sample
test. Export the rows with **Unduh CSV**.

[Methodology, metric definitions and API](docs/STRATEGY_COMPARISON.md).

## Initial research results

The [90-day study](study/RESULTS.md) (30 September–28 December 2026, 20:00–22:00 JST) includes daily balances and a transaction journal.

| Metric | Result |
| --- | ---: |
| Starting capital | ¥5,000 |
| Complete sessions | 81 / 90 |
| Trades | 35 |
| Winning / losing trades | 9 / 26 |
| Net return after modeled costs | -1.94% |
| Ending balance | ¥4,903.04 |
| Maximum end-of-session drawdown | 2.15% |

The initial strategy lost money after modeled costs. Nine sessions lacked complete data. These results are not evidence of future profitability.

## Connection diagnostics

Use **Cek REST GMO Coin** (service status, ticker response and completed-day candles)
or **Cek WebSocket (20 dtk)** in Simulasi langsung while no session is active.
REST ticker's timestamp describes the last trade, not the socket or response age.
The WebSocket diagnostic reports distinct accepted snapshots, repeated and rejected frames,
transport state, quote freshness and reconnect/failure counts; it places no orders
and creates no paper journal entry.

```sh
docker compose exec -T trademori python app.py --check
docker compose exec -T trademori python app.py --check-ws
```

The CLI commands exit with code 0 on success. Do not run a separate CLI diagnostic
while a session or dashboard WebSocket diagnostic is active: it is a different process.
Public REST requests have a 10-second socket timeout and bounded retry.
Paper updates run in a backend worker. Temporary data errors before entry are retried
for up to two minutes, subject to signal timing. An interrupted open position stays
unresolved; missing fills are never invented.

## Modes

- **Demo sintetis** runs a deterministic synthetic path on local startup. The numbers test the software, not the strategy's profitability.
- **GMO Coin · Historis** downloads public spot candles for 7, 30 or 90 days. Select a final JST date, a two-hour window and click **Jalankan uji**. Leave the date blank for yesterday. Select 90 days ending 2026-12-28, 20:00 JST with unchanged defaults to reproduce the included study if the source still provides the same data. The in-memory cache clears on exit. A failed download aborts the test rather than substituting synthetic data.
- **Impor CSV lokal** accepts UTF-8, comma separated files up to 5 MB. One row per five-minute candle, timestamp at interval start in JST unless an offset is supplied. Use BTC/JPY spot prices, BTC volume and this exact header. Supply 24 session bars and the selected strategy’s warm-up bars for at least one day. The example row is illustrative.
- **Simulasi langsung** reads public quotes only when you click **Mulai simulasi**. Start just before the desired session, e.g. 19:59 JST for 20:00. Each start creates a fresh virtual balance. The first complete five-minute bar starts at the next five-minute boundary. See [signal timing](#strategy-selection) for each strategy. If no signal occurs, the session ends after 90 minutes. The maximum holding window ends two hours from the first bar. This is a rolling session independent of the historical time selector.

```csv
time,open,high,low,close,volume
2026-01-01 20:00,10000000,10020000,9995000,10015000,0.7
```

Reopening the browser retrieves the current session while the worker is running. A manual stop uses a fresh WebSocket bid only when the feed is healthy and continuous since entry. Feed counters are frozen at session end and a compact summary is stored as a journal event. Unreviewed unresolved positions block new sessions across restarts. See the recovery guide.

## Experiment design

- Spot symbol `BTC` only. No borrowing, shorting, averaging down, scaling in, daily profit quota or repeated entries. One entry attempt per session.
- For Breakout, the initial range spans the first three completed five-minute bars. Through bar 18, require a close above the range high following a close at or below it. Volume must exceed the prior three-bar average.
- History buys at the next open plus slippage, exits on a stop, target or final close. If both levels occur in one bar the stop wins, except when the bar opens beyond a level. Adverse opening gaps execute at the open before slippage. The exit timestamp labels the start of the exit bar. Missing or zero-volume bars invalidate the whole window. Missing windows may bias estimates. CSV days with no rows are not counted.
- Forward paper trading buys at the observed ask and sells on a sampled bid, both with additional adverse slippage. This can miss intrabar moves. There is no exchange-side protection. The history approximation uses trade prices and its slippage setting must also cover the spread.
- Default fee 0.05% per fill, rounded up to whole JPY; no subsequent rebates modeled. Default adverse slippage 0.05% per side is an assumption. Position size is rounded down to 0.00001 BTC. Stop 0.8% and target 1.6% are price distances from the simulated entry. Net reward/risk is lower after costs. Quantity is limited by cash and a planned stop loss of 0.5% of the lesser of current or starting equity. The initial cap is ¥5,000. Gaps can exceed the planned loss. A trade can be skipped if costs consume the target or no lot fits.
- P&L is in yen before tax. Drawdown uses end-of-session balances. The stress run resizes trades with double the slippage. No latency model, order-book depth, partial fills, matching queue, settlement rounding beyond fees, deposit/withdrawal costs or tax treatment. Even a positive test does not guarantee future returns.

## Development

```powershell
uv run --no-project --python 3.12 --with-requirements requirements.txt python -m unittest discover -s tests -v
```

Signal functions and the strategy registry live in `trademori/strategy.py`. Indicator calculations live in `trademori/indicators.py`. Sizing and fills live in `execution.py`. The historical runner and forward session use the same signals and cost model. `market.py` and `feed.py` handle public market data and connection diagnostics. `stream.py` owns the public WebSocket connection and freshness tracking. The HTTP server binds to loopback by default, serves fixed assets and accepts same-app requests using a per-process token. Do not expose it to the internet.

## Continuous integration

GitHub Actions runs unit tests, Python and JavaScript syntax checks, an offline comparison UI logic test, a Docker build, an HTTP smoke test and a container recreation check with journal API verification on pull requests and pushes to main. Tests do not require exchange credentials or live market data.

```sh
docker compose exec -T trademori uv run --no-project python -m unittest discover -s tests -v
docker compose exec -T trademori uv run --no-project python app.py --check
```

The second command is a manual live connectivity diagnostic, not a CI requirement.

## Roadmap

Remaining work includes independent forward validation, exchange execution reconciliation, live protection and recovery drills.

## Before any live integration

There is no switch to enable real trading. Re-evaluate the strategy on unseen data and record a separate forward sample after all costs. Compare with staying in cash. If results are negative, stop at simulation. Do not fund this project with rent, loans or emergency savings.

A future live adapter needs a supported account, current lot/fee checks, trading-only credentials outside the UI, no withdrawals, explicit arming per run, durable order IDs, reconciliation of partial fills and restart state, daily risk limits across restarts, and tested emergency exits. Confirm outstanding orders are cancelled and balances reconciled before shutdown. Exchange orders and holdings can survive crashes or a closed laptop. If exchange-side protection and emergency recovery cannot be verified, keep trading manual or simulated.

- [GMO Coin public API](https://api.coin.z.com/docs/en/)
- [Spot trading rules](https://coin.z.com/jp/corp/product/info/exchange/)
- [Current instrument metadata](https://api.coin.z.com/public/v1/symbols)
