CREATE TABLE risk_events (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('halt','resume','review')),
    session_id TEXT REFERENCES sessions(id),
    note TEXT NOT NULL CHECK(length(trim(note)) > 0),
    UNIQUE(session_id, action)
);
