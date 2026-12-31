CREATE TABLE shadow_orders (
    session_id TEXT NOT NULL REFERENCES trades(session_id),
    side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
    quote_at TEXT NOT NULL,
    requested TEXT NOT NULL,
    filled TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('filled','partial_cancelled','cancelled')),
    detail TEXT NOT NULL,
    PRIMARY KEY(session_id,side)
);
