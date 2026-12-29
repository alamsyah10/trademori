# Trademori 0.1.3

A local-only Python lab for testing a BTC/JPY spot strategy. No account, trading permissions, API keys, hosting, dependencies or paid database. The dashboard is in Indonesian. This version **cannot send orders**.

The [90-day study](study/RESULTS.md) includes a transaction journal and daily balances. The initial strategy **lost money** after modeled costs.

## Quick start

Extract the ZIP. In the directory containing `app.py`, run one command in PowerShell.

```powershell
uv run --no-project --python 3.12 python app.py
```

If Python 3.11+ is already installed, `py app.py` on Windows or `python3 app.py` on macOS/Linux also works. The standard library is sufficient. uv may download Python on the first run.

Open http://127.0.0.1:8765/ in a current browser on the same computer if it does not open automatically. Keep the terminal running. To end a session, click **Hentikan simulasi**, then press Ctrl+C in the terminal. No startup service is installed. If the port is occupied, stop the previous instance.

## Connection diagnostics

Use **Cek koneksi GMO Coin** on the local dashboard or `python app.py --check` (exit code 0 on success). Three independent checks read market status, BTC/JPY quote freshness and a recent completed trading day. No credentials are required. Public requests have a 10-second socket timeout and one retry for transient transport errors. Paper updates run in a backend worker. Temporary feed errors before entry are retried for up to two minutes; missed or stale signals are never replayed. An interrupted open position is retained as unresolved, not fabricated as a completed trade.

## Modes

- **Demo sintetis** runs a deterministic synthetic path on local startup. The numbers test the software, not the strategy's profitability.
- **GMO Coin · Historis** downloads public spot candles for 7, 30 or 90 days. Select a final JST date, a two-hour window and click **Jalankan uji**. Leave the date blank for yesterday. Select 90 days ending 2026-12-28, 20:00 JST with unchanged defaults to reproduce the included study if the source still provides the same data. The in-memory cache clears on exit. A failed download aborts the test rather than substituting synthetic data.
- **Impor CSV lokal** accepts UTF-8, comma separated files up to 5 MB. One row per five-minute candle, timestamp at interval start in JST unless an offset is supplied. Use BTC/JPY spot prices, BTC volume and this exact header. Supply all 24 bars in at least one selected session. The example row is illustrative.
- **Simulasi langsung** reads public quotes only when you click **Mulai simulasi**. Start just before the desired session, e.g. 19:59 JST for 20:00. Each start creates a fresh virtual balance. The first complete five-minute bar starts at the next five-minute boundary. A signal cannot occur until four bars close. If no signal occurs, the session ends after 90 minutes. The maximum holding window ends two hours from the first bar. This is a rolling session independent of the historical time selector.

```csv
time,open,high,low,close,volume
2026-01-01 20:00,10000000,10020000,9995000,10015000,0.7
```

Keep Python and the computer running. The browser only displays worker state; reopening the page retrieves the current session. A manual stop uses a recent bid only when the feed is healthy. Unresolved positions block new sessions until the process is restarted; record them before restarting. State remains in memory, and only CSV exports persist. No live orders.

## Experiment design

- Spot symbol `BTC` only. No borrowing, shorting, averaging down, scaling in, daily profit quota or repeated entries. One entry attempt per session.
- The initial range spans the first three completed five-minute bars. Through bar 18, require a close above the range high following a close at or below it. Volume must exceed the prior three-bar average.
- History buys at the next open plus slippage, exits on a stop, target or final close. If both levels occur in one bar the stop wins, except when the bar opens beyond a level. Adverse opening gaps execute at the open before slippage. The exit timestamp labels the start of the exit bar. Missing or zero-volume bars invalidate the whole window. Missing windows may bias estimates. CSV days with no rows are not counted.
- Forward paper trading buys at the observed ask and sells on a sampled bid, both with additional adverse slippage. This can miss intrabar moves. There is no exchange-side protection. The history approximation uses trade prices and its slippage setting must also cover the spread.
- Default fee 0.05% per fill, rounded up to whole JPY; no subsequent rebates modeled. Default adverse slippage 0.05% per side is an assumption. Position size is rounded down to 0.00001 BTC. Stop 0.8% and target 1.6% are price distances from the simulated entry. Net reward/risk is lower after costs. Quantity is limited by cash and a planned stop loss of 0.5% of the lesser of current or starting equity. The initial cap is ¥5,000. Gaps can exceed the planned loss. A trade can be skipped if costs consume the target or no lot fits.
- P&L is in yen before tax. Drawdown uses end-of-session balances. The stress run resizes trades with double the slippage. No latency model, order-book depth, partial fills, matching queue, settlement rounding beyond fees, deposit/withdrawal costs or tax treatment. Even a positive test does not guarantee future returns.

## Development

```powershell
uv run --no-project --python 3.12 python -m unittest discover -s tests -v
```

The strategy is a pure function in `trademori/strategy.py`. Sizing and fills live in `execution.py`. The historical runner and forward session use the same signals and cost model. Only `market.py` calls the public market API. The HTTP server binds to loopback, serves fixed assets and accepts same-app requests using a per-process token. Do not expose it to the internet.

## Before any live integration

There is no switch to enable real trading. Re-evaluate the strategy on unseen data and record a separate forward sample after all costs. Compare with staying in cash. If results are negative, stop at simulation. Do not fund this project with rent, loans or emergency savings.

A future live adapter needs a supported account, current lot/fee checks, trading-only credentials outside the UI, no withdrawals, explicit arming per run, durable order IDs, reconciliation of partial fills and restart state, daily risk limits across restarts, and tested emergency exits. Confirm outstanding orders are cancelled and balances reconciled before shutdown. Exchange orders and holdings can survive crashes or a closed laptop. If exchange-side protection and emergency recovery cannot be verified, keep trading manual or simulated.

- [GMO Coin public API](https://api.coin.z.com/docs/en/)
- [Spot trading rules](https://coin.z.com/jp/corp/product/info/exchange/)
- [Current instrument metadata](https://api.coin.z.com/public/v1/symbols)

## Docker (optional)

Install Docker Desktop with Compose v2. Stop any local Trademori process first.

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f
```

Open http://127.0.0.1:8765/ manually. The container uses Python 3.12 and uv without a project environment (no external Python dependencies). The published port is loopback-only; do not expose this unauthenticated dashboard to other hosts or untrusted containers. The health check checks HTTP liveness, not GMO connectivity or worker progress.

```sh
docker compose exec trademori uv run --no-project python -m unittest discover -s tests -v
docker compose exec trademori uv run --no-project python app.py --check
docker compose down
```

Stop the virtual session and export CSV before stopping or rebuilding the container. Session state is still in memory: restart policies do not recover sessions or positions. Docker must remain running and the computer must stay awake. No persistent volume is required yet.
