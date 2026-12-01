CREATE TABLE portfolio_executions (
    thread_id TEXT PRIMARY KEY,
    utc_day TEXT NOT NULL,
    started_at DOUBLE PRECISION NOT NULL,
    finished_at DOUBLE PRECISION,
    llm_attempts INTEGER NOT NULL DEFAULT 0,
    CHECK (llm_attempts >= 0),
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE INDEX portfolio_executions_day
    ON portfolio_executions (utc_day);
