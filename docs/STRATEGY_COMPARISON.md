# Strategy comparison (v0.5.0)

The comparison mode evaluates the four registered strategy defaults on identical
BTC/JPY spot candle data. This is historical simulation, not a trading signal,
parameter optimizer, or recommendation to fund a strategy.

## Reproduce an experiment

1. Open **Uji historis**, choose a source (demo, GMO Coin or CSV), session hour,
   date range where available, and common initial capital, fee and slippage.
2. Click **Bandingkan semua strategi**. The normal **Jalankan uji** button still
   backtests the selected strategy and custom parameters.
3. Check the number of common eligible sessions and the reasons for excluded
   dates. Read the metrics side by side; no strategy is ranked or selected.
4. Download the summary CSV. Keep the source candle file or the GMO Coin date
   range and experiment settings to make later comparisons meaningful.

All four strategies use registered default parameters. Their execution rules,
capital cap, position sizing, stop/target, next-open entries and one-entry
limit are unchanged. Market data is loaded once (with the largest warm-up
requirement), then evaluated locally. Existing REST pacing and caching apply.

## Data coverage

Each candidate JST date must have 24 consecutive five-minute session candles
and 60 immediately preceding warm-up candles, all with positive volume.
Dates failing either test are excluded from every strategy, including Breakout
which would otherwise need no warm-up. If both tests fail, the date is counted
as an incomplete session, not twice. A duplicate candle timestamp rejects the
whole input. No eligible dates produce an error, not an empty performance table.

For GMO Coin, candidates are precisely the requested dates. For CSV and demo,
candidates are dates represented in the supplied data (including dates
containing only warm-up bars, which can be excluded). Dates entirely absent from
a CSV cannot be inferred. The report exports the eligible dates and excluded
dates with reasons. Missing windows can bias results.

## Calculations

Each strategy starts at the same initial capital and compounds its realized
net P&L independently, subject to the existing risk and exposure caps.

| Metric | Calculation |
| --- | --- |
| Net P&L | Ending balance minus initial capital, after modeled fees and slippage |
| Return | Net P&L / initial capital × 100 |
| Trades | Closed simulated trades |
| Win rate | Positive-net trades / all closed trades × 100, including flat trades in the denominator |
| Profit factor | Sum of positive trade net P&L / absolute sum of negative trade net P&L |
| Expectancy | Net P&L / closed trade count (JPY per trade) |
| Drawdown | Largest percent drop from prior end-of-session equity peak, including initial capital |
| Fees | Sum of modeled fees, already deducted from P&L |
| No signal | Eligible sessions without a signal |
| Rejected | Eligible sessions with a signal but no permitted entry due to modeled costs or sizing |
| Slippage 2× | Entire sample rerun with double adverse slippage per side and the same fee; positions are resized |
| Early / late P&L | Independent reruns of chronological halves, each from the original capital |

Win rate and expectancy are undefined without closed trades; profit factor is
undefined without losing trades. These values are JSON null, blank in CSV and
an em dash on screen, not infinity or zero. A strategy with no trades has
zero net P&L and zero fees. A strategy with losses but no gains has profit
factor zero. A cash-only comparison with no interest has zero net P&L.

The early/late boundary occurs after floor(candidate date count / 2) candidate
dates, before excluding bad data; the late half gets the extra candidate if
the count is odd. An empty eligible half has null metrics. Both halves reuse
only their own eligible dates and the original starting capital, so their
P&L need not sum to the full-sample P&L. No parameters are fit on either half.
This is a descriptive stability check, not held-out or walk-forward validation.
Small trade counts, modeled rather than measured costs, and missing candles
limit the conclusions. End-of-session drawdown misses intrabar losses.

## HTTP API

`POST /compare` uses the same loopback Host check and `X-Session` header as
`POST /test`. Example request body:

```json
{"source":"gmo","days":30,"end":"2026-12-28","hour":20,"capital":5000,"fee":"0.05","slip":"0.05"}
```

The demo source needs no dates. The CSV source needs the existing `csv` text
field. The optional single-run `strategy` and `params` fields are ignored;
the comparison is always of defaults.

The response contains source, actual date range, hour, inputs, candidate and
eligible counts, eligible dates, excluded dates and reasons, chronological
half date boundary/counts, and one row per strategy. Every row includes
strategy parameters, full-sample metrics, stress net P&L and nullable
early/late metrics. Invalid input uses the same HTTP 400 response as the
single-run endpoint. No journal writes, database schema changes, or private
API requests occur.

## Testing

Run the existing Python 3.12 unit tests and the offline JavaScript logic test:

```powershell
uv run --no-project --python 3.12 --with-requirements requirements.txt python -m unittest discover -s tests -v
node tests/test_comparison_ui.js
```

The JavaScript test verifies rendering, CSV quoting and switching tabs with
a minimal DOM stub. CI runs it without external price data or browser packages.
