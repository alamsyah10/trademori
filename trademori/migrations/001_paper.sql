-- Decimal values use TEXT to avoid conversion to SQLite floating point.
-- All timestamps are ISO 8601 with an explicit JST offset.
CREATE TABLE sessions (
    id TEXT PRIMARY KEY NOT NULL,
    strategy_name TEXT NOT NULL,
    strategy_config TEXT NOT NULL,
    initial_balance TEXT NOT NULL,
    final_balance TEXT,
    created_at TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL CHECK (status IN
        ('running', 'completed', 'stopped', 'interrupted', 'unresolved')),
    end_reason TEXT
);

-- The current strategy allows at most one position in a session.
CREATE TABLE trades (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id),
    status TEXT NOT NULL CHECK (status IN ('open', 'closed', 'unresolved')),
    entry_at TEXT NOT NULL,
    entry_price TEXT NOT NULL,
    quantity TEXT NOT NULL,
    stop_price TEXT NOT NULL,
    target_price TEXT NOT NULL,
    planned_loss TEXT NOT NULL,
    exit_at TEXT,
    exit_price TEXT,
    fees TEXT,
    net_pnl TEXT,
    exit_reason TEXT,
    CHECK ((status = 'closed' AND exit_at IS NOT NULL AND exit_price IS NOT NULL
            AND fees IS NOT NULL AND net_pnl IS NOT NULL AND exit_reason IS NOT NULL)
        OR (status <> 'closed' AND exit_at IS NULL AND exit_price IS NULL
            AND fees IS NULL AND net_pnl IS NULL AND exit_reason IS NULL))
);

CREATE TABLE session_events (
    session_id TEXT NOT NULL REFERENCES sessions(id),
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    PRIMARY KEY (session_id, sequence)
);
CREATE INDEX sessions_status ON sessions(status);
