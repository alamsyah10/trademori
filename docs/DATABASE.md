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
