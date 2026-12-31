# Paper trading database

[Project overview](../README.md#architecture) · [Read session history](../README.md#paper-journal) · [Schema v1](../trademori/migrations/001_paper.sql)

Trademori creates a journal entry as soon as a paper session starts, even if
the strategy never buys BTC. A session with no trade is useful evidence when
counting how often the strategy finds a signal. Historical backtests, synthetic
runs and individual price polls stay out of this database.

## Entity relationship diagram

```mermaid
erDiagram
    sessions ||--o| trades : records
    sessions ||--o{ session_events : logs

    sessions {
        TEXT id PK
        TEXT strategy_name
        TEXT strategy_config
        TEXT initial_balance
        TEXT final_balance
        TEXT created_at
        TEXT window_start
        TEXT window_end
        TEXT ended_at
        TEXT status
        TEXT end_reason
    }

    trades {
        TEXT session_id PK, FK
        TEXT status
        TEXT entry_at
        TEXT entry_price
        TEXT quantity
        TEXT stop_price
        TEXT target_price
        TEXT planned_loss
        TEXT exit_at
        TEXT exit_price
        TEXT fees
        TEXT net_pnl
        TEXT exit_reason
    }

    session_events {
        TEXT session_id PK, FK
        INTEGER sequence PK
        TEXT created_at
        TEXT event_type
        TEXT message
    }
```

- **One session, zero or one trade.** The strategy allows a single entry.
  `trades.session_id` is both the primary key and a reference to `sessions.id`.
  Closing a position updates its row. A strategy that opens multiple positions
  per session would require a schema change.
- **One session, many events.** The pair `(session_id, sequence)` identifies each
  event. The schema allows zero events, but the application writes a `start`
  event with every new session. Order by `sequence` to follow events even if
  two share a timestamp.
- **Independent runs.** Each session records its settings as JSON and starts
  with its own virtual balance. Its journal ID is separate from the browser's
  session token.

## Session lifecycle

| Session status | Trade status | What the record means |
| --- | --- | --- |
| `running` | No row or `open` | The worker is waiting for a signal or monitoring a position. |
| `completed` | No row or `closed` | The session ended normally, including runs with no entry. |
| `stopped` | No row or `closed` | The user stopped the session. A recent valid bid allows a simulated sale. |
| `interrupted` | No row | An interruption ended the session before a position opened. |
| `unresolved` | `unresolved` | A position opened, but the simulator could not establish a valid exit. |

For example, suppose the server stops after a virtual purchase. On the next
startup, Trademori adds a `restart` event and marks both the session and trade
as `unresolved`. The event time records when the server discovered the interruption.
It leaves `ended_at`, `exit_at`, `exit_price`, `exit_reason`, `fees`, `net_pnl`
and `final_balance` empty. A restart before entry produces an `interrupted` session.
Neither case resumes trading.

Only completed and manually stopped sessions have a final balance. For a run
without an entry, the final balance equals the initial balance. Keep missing
outcomes separate from zero returns when analyzing the journal.

## Inspect the journal

Run the [history command](../README.md#paper-journal) for a quick summary.
For a closer look, open the database with a read-only SQLite client.
This query includes sessions without trades and preserves unknown outcomes.

```sql
SELECT s.id, s.created_at, s.status, s.final_balance,
       t.status AS trade_status, t.quantity, t.net_pnl
FROM sessions AS s
LEFT JOIN trades AS t ON t.session_id = s.id
ORDER BY s.rowid DESC
LIMIT 20;
```

To inspect an interruption, bind `:session_id` to an ID from the first query.

```sql
SELECT sequence, created_at, event_type, message
FROM session_events
WHERE session_id = :session_id
ORDER BY sequence;
```

## Storage and migrations

| Runtime | Database location |
| --- | --- |
| Local Python or uv | `data/trademori.db` inside the project |
| Docker Compose | `/app/data/trademori.db` inside the `trademori-data` volume |

Local and Docker runs use separate databases. Keep the Compose project name
stable to reuse the same volume. **Running `docker compose down -v` deletes
the volume and its history.** Stop the server before copying the database for
a backup. Use only one server per database because startup marks unfinished
runs as interrupted or unresolved.

- **Amounts.** SQLite stores decimal values as `TEXT`. Read them with Python's
  `Decimal` for calculations. Text sorting is lexicographic. Prices are JPY per
  BTC, quantities are BTC, and balances, fees and profit or loss are JPY.
- **Timestamps.** Times use ISO 8601 with the JST offset `+09:00`.
  `created_at` records when the session was requested. `window_start` and
  `window_end` describe the planned two-hour trading window.
- **Writes.** The [journal](../trademori/storage.py) enables foreign keys on
  each connection. It saves the session, optional trade and new events in one
  transaction. A failed write halts trading. The worker retries the pending
  save while the process is alive.
- **Migrations.** Startup checks `PRAGMA user_version` and applies each pending
  migration in a transaction with its version update. A newer schema stops
  startup. To evolve the schema, add the next numbered SQL file to
  [migrations](../trademori/migrations), append its filename to `MIGRATIONS`
  in `storage.py`, and update the diagram and [storage tests](../tests/test_storage.py).

## Journal analytics

The dashboard reads the v1 schema through a separate read-only SQLite connection.
Each request uses a single snapshot. A later export or refresh may include newer
events. Reading never triggers restart recovery, a market poll or a trade.

| GET endpoint | Result |
| --- | --- |
| `/api/sessions` | `items`, `page`, `pages` and `stats` for the full selection |
| `/api/sessions/{id}` | Session with decoded settings, nullable trade and events in sequence order |
| `/api/sessions.csv` | One row per matching session, newest first, UTF-8 with BOM and blank missing values |

Use the dashboard's `X-Session` header on the same loopback host. The ID in
the detail URL is the journal ID from the list. It cannot control a simulation.
Both list and export accept optional `start`, `end` (YYYY-MM-DD), `status` and `strategy`
filters. Bounds include both dates and apply to `created_at` in JST, even for
a trade that closes after midnight. Only the list accepts `page`, starting
at 1 with 20 rows per page. A page past the end returns the last page.
An empty selection returns page 1 with no items. Invalid filters return 400,
missing access returns 403 and unknown IDs return 404.

### Strategy snapshots

The v1 schema also supports v0.4.0. Each new paper session records a stable
`strategy_name` and stores the validated indicator inputs under `params` in
`strategy_config`. The existing fee, slippage, capital and risk fields remain at
the top level. The integer `warmup` counts five-minute candles. Older Breakout
rows remain readable with empty parameters and zero warm-up. No data rewrite
is needed.

See [available strategies and inputs](../README.md#strategy-selection).
For example, `/api/sessions?strategy=ema_crossover&status=completed`
limits both the table and metrics to completed EMA sessions. The same filters
work on `/api/sessions.csv`. A strategy filter groups all parameter combinations
for that strategy. Open session details or inspect the exported configuration
to distinguish individual parameter sets.

### Metric definitions

- Count every selected session once. Count unresolved sessions separately.
  Only `closed` trades contribute realized P&L. A manual sale with a valid
  exit counts. An open or unresolved position and a session without an entry
  contribute no trade, even if a final balance is available.
- Use stored net results after costs, in JPY. Sum them in exit order to
  draw the curve, starting at zero. A separate virtual balance is funded
  for each session. No capital is carried forward between paper sessions.
- Win rate is positive trades divided by all closed trades, as a percentage.
  A zero result is a closed trade and counts as a draw. Average wins and
  losses use strictly positive and negative results respectively.
- Profit factor is the sum of positive results divided by the absolute
  sum of losses. It is null with no losses. With no closed trades, net
  P&L and win rate are null, and the curve is empty. Monetary values
  and ratios use Decimal on the server and decimal strings in JSON.
- For example, results of +30, −10 and 0 yen plus a stopped session with
  no entry give four sessions, three closed trades, +20 yen, a 33.33% win
  rate and a profit factor of 3. The chart contains three exits.


### Market feed summary (v0.4.2)

When a paper session ends after its WebSocket feed has started, a
`feed_summary` event records the cumulative frame, accepted snapshot, duplicate,
rejection, reconnect, failure and quote gap counts, and the last known error
if any. It precedes the terminal event, so the session's end reason and trade
state retain their existing meaning. The dashboard freezes the final detailed
feed status in memory. The compact summary is visible in **Lihat** even after a
server restart. An abrupt process exit may prevent this summary from being saved.
No schema migration is required.

## v0.9 additions

Schema 2 adds the persistent risk audit. Schema 3 adds shadow fills. Both migrations
run at server startup. Older journal rows have no inferred snapshots or decisions.

```mermaid
erDiagram
    sessions ||--o| trades : contains
    sessions ||--o{ session_events : records
    sessions o|--o{ risk_events : reviews
    trades ||--o{ shadow_orders : models
    risk_events {
        INTEGER id PK
        TEXT at
        TEXT action
        TEXT session_id FK
        TEXT note
    }
    shadow_orders {
        TEXT session_id PK,FK
        TEXT side PK
        TEXT quote_at
        TEXT requested
        TEXT filled
        TEXT state
        TEXT detail
    }
```

The last halt/resume event controls new sessions. Review retains the original
unresolved row. Decision events use session_events. Shadow detail holds local
level fills and costs. Do not add these results to realized paper P&L.
The independent research.db holds candles(day, payload) and experiments(id, at,
report). Back it up separately when the research CLI is idle.

## Research Lab v0.9.1

Database terpisah `data/research.db` menyimpan candle per hari bursa dalam
`candles(day, payload)` dan laporan JSON di `experiments(id, at, report)`.
Tabel baru `market_rules(id INTEGER PRIMARY KEY, at TEXT NOT NULL, payload TEXT NOT NULL)`
menyimpan setiap pengambilan aturan publik BTC. Laporan baru memuat salinan
aturan yang digunakan, asumsi biaya, hash data dan hasil tiap periode.
Katalog dapat membaca database lama tanpa membuat tabel. Perintah riset
menginisialisasi tabel yang belum ada. Skema jurnal simulasi tetap sama.

## v0.9.9

Skema jurnal tetap versi 3. Simulasi adaptif menyimpan sampel di
`data/depth.db`, tabel `samples(session, stamp, generation, imbalance, levels)`.
Pasangan session dan stamp unik. Data kedalaman menyimpan lima level tiap sisi,
maksimum 25.000 sampel. Kegagalan penulisan menghentikan sesi adaptif.
Backup ops hanya mencakup jurnal utama. Salin database tambahan saat aplikasi
berhenti jika diperlukan. Validasi adaptif berada di memori hingga pekerjaan
berikutnya atau restart. Ekspor JSON secara terpisah.
Tabel intents dan executions hanya digunakan dalam simulasi adapter offline.
