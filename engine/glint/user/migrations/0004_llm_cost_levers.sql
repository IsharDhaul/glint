-- USER_SCHEMA_VERSION 4 (CONTRACT PR for WT-68, nebula-cost-levers; docs/nebula/NEBULA.md N7, N8).
-- A one-hour cache write costs 2x base input against 1.25x for five minutes, so a call can't be
-- priced from one write count: cache_write_tokens stays the total (both TTLs), and
-- cache_write_1h_tokens is the one-hour share. batch_id: the Message Batch a call went through,
-- NULL for a live call (every row before this migration), so usage can report batch savings.
ALTER TABLE llm_calls ADD COLUMN cache_write_1h_tokens INTEGER NOT NULL DEFAULT 0;
ALTER TABLE llm_calls ADD COLUMN batch_id TEXT;

-- The spend ladder: one row each time a step held work back (a review for a name with no trigger,
-- the weekly reflection, a scheduled debate), with month-to-date spend and the threshold passed.
CREATE TABLE llm_ladder_events (                   -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    step TEXT NOT NULL,                          -- LadderStep
    month TEXT NOT NULL,                         -- first day of the UTC month counted
    spent_usd REAL NOT NULL,                     -- month-to-date spend when the step held work back
    threshold_usd REAL NOT NULL,                 -- the config value passed
    purpose TEXT,                                -- the work held back, e.g. reflection
    run_id TEXT,
    ref_kind TEXT,
    ref_id TEXT,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX llm_ladder_events_month ON llm_ladder_events (owner_id, month);

CREATE TRIGGER llm_ladder_events_no_update BEFORE UPDATE ON llm_ladder_events
BEGIN SELECT RAISE(ABORT, 'llm_ladder_events is insert-only'); END;
CREATE TRIGGER llm_ladder_events_no_delete BEFORE DELETE ON llm_ladder_events
BEGIN SELECT RAISE(ABORT, 'llm_ladder_events is insert-only'); END;
