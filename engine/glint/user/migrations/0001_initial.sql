-- USER_SCHEMA_VERSION 1 (WT-18): every table in PLAN.md §4.4.
-- Conventions: ids are TEXT (uuid4 hex) so the schema maps onto Postgres; timestamps are ISO 8601
-- UTC TEXT; dates are ISO TEXT; booleans are INTEGER 0/1; *_json columns hold JSON TEXT; money is
-- REAL dollars; fractions are fractions (0.15). Every table but owners and schema_migrations has
-- owner_id NOT NULL. Insert-only tables get triggers at the end of this file.
-- Forward-only: never edit this file after it merges. A change is a new numbered migration.

CREATE TABLE owners (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    is_local INTEGER NOT NULL CHECK (is_local IN (0, 1)),
    settings_json TEXT NOT NULL DEFAULT '{}',   -- theme etc. (WT-12, /api/me/settings)
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX owners_one_local ON owners (is_local) WHERE is_local = 1;

-- schema_migrations is created by the runner before any migration (glint.user.db).

-- --- Saved screens, watchlists, layouts (WT-12) ---------------------------------------------

CREATE TABLE saved_screens (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    name TEXT NOT NULL,
    screen_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE screen_runs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    screen_id TEXT NOT NULL REFERENCES saved_screens(id),
    build_id TEXT NOT NULL,
    tickers_json TEXT NOT NULL,
    counts_json TEXT NOT NULL,
    run_at TEXT NOT NULL,
    UNIQUE (screen_id, build_id)
);

CREATE TABLE watchlists (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE watchlist_items (
    owner_id TEXT NOT NULL REFERENCES owners(id),
    watchlist_id TEXT NOT NULL REFERENCES watchlists(id),
    ticker TEXT NOT NULL,
    note TEXT,
    added_at TEXT NOT NULL,
    PRIMARY KEY (watchlist_id, ticker)
);

CREATE TABLE layouts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    page TEXT NOT NULL,
    layout_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (owner_id, page)
);

-- --- Model calls and jobs (WT-21) -----------------------------------------------------------

CREATE TABLE llm_calls (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    purpose TEXT NOT NULL,
    surface TEXT NOT NULL,                       -- LlmSurface
    model_role TEXT NOT NULL,                    -- ModelRole
    model TEXT NOT NULL,
    prompt_name TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL,                      -- 0 on a cache hit
    cache_hit INTEGER NOT NULL CHECK (cache_hit IN (0, 1)),
    grounded INTEGER CHECK (grounded IN (0, 1)), -- null: no grounding for this purpose
    attempts INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    run_id TEXT,                                 -- per-run budget (D22)
    ref_kind TEXT,                               -- what it was for, e.g. research_report
    ref_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX llm_calls_month ON llm_calls (owner_id, created_at);

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    kind TEXT NOT NULL,
    status TEXT NOT NULL,                        -- JobStatus
    ref_kind TEXT,
    ref_id TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

-- --- Research, valuation, calls, pitches (WT-25, WT-28, WT-29, WT-30, WT-32) ---------------

CREATE TABLE research_reports (                  -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    ticker TEXT NOT NULL,
    cik TEXT NOT NULL,
    build_id TEXT NOT NULL,
    accessions_json TEXT NOT NULL,
    prompt_version TEXT,                         -- null for a plain report
    mode TEXT NOT NULL,                          -- ReportMode
    plain_reason TEXT,                           -- why there's no narrative
    digest_json TEXT NOT NULL,
    narrative_json TEXT,
    grounding_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX research_reports_ticker ON research_reports (owner_id, ticker, created_at);

CREATE TABLE claims (                            -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    report_id TEXT NOT NULL REFERENCES research_reports(id),
    key TEXT NOT NULL,                           -- stable within the report, e.g. roic.ttm
    value REAL NOT NULL,
    unit TEXT NOT NULL,                          -- Unit
    source_kind TEXT NOT NULL,                   -- ClaimSource
    source_id TEXT NOT NULL,                     -- metric id, line item, ...
    basis TEXT,                                  -- Basis
    period_end TEXT,
    accession TEXT,
    filed TEXT,
    build_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (report_id, key)
);

CREATE TABLE valuations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    ticker TEXT NOT NULL,
    cik TEXT NOT NULL,
    build_id TEXT NOT NULL,
    kind TEXT NOT NULL,                          -- ValuationKind
    assumptions_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    set_by TEXT NOT NULL,                        -- AssumptionSetter
    created_at TEXT NOT NULL
);

CREATE TABLE stress_reads (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    call_id TEXT NOT NULL,
    cik TEXT,                                    -- always null for a fictional call (§4.6)
    fictional INTEGER NOT NULL CHECK (fictional IN (0, 1)),
    detector_version TEXT NOT NULL,
    features_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (NOT (fictional = 1 AND cik IS NOT NULL)),
    CHECK (fictional = 1 OR call_id NOT LIKE 'fict-%')
);

CREATE TABLE pitches (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    report_id TEXT NOT NULL REFERENCES research_reports(id),
    ticker TEXT NOT NULL,
    direction TEXT NOT NULL,                     -- Direction
    content_json TEXT NOT NULL,
    sizing_json TEXT NOT NULL,                   -- from the limit checker, never the model
    prompt_version TEXT,
    created_at TEXT NOT NULL
);

-- --- The paper fund (WT-22, WT-26, WT-33) ---------------------------------------------------

CREATE TABLE funds (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    name TEXT NOT NULL,
    inception TEXT NOT NULL,                     -- first session
    starting_capital REAL NOT NULL CHECK (starting_capital > 0),
    created_at TEXT NOT NULL
);

CREATE TABLE mandates (                          -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    version INTEGER NOT NULL,
    limits_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (fund_id, version)
);

CREATE TABLE proposals (                         -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    ticker TEXT NOT NULL,
    cik TEXT NOT NULL,
    action TEXT NOT NULL,                        -- TradeAction
    direction TEXT NOT NULL,                     -- Direction
    size REAL NOT NULL,                          -- target weight, fraction of NAV
    report_id TEXT REFERENCES research_reports(id),
    pitch_id TEXT REFERENCES pitches(id),
    created_at TEXT NOT NULL
);

CREATE TABLE agent_turns (                       -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    turn_order INTEGER NOT NULL,
    agent TEXT NOT NULL,                         -- AgentRole
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    inputs_json TEXT NOT NULL,                   -- build id, accessions, book, limit results
    output_json TEXT,                            -- null when withheld
    grounded INTEGER NOT NULL CHECK (grounded IN (0, 1)),
    withheld INTEGER NOT NULL CHECK (withheld IN (0, 1)),
    llm_call_id TEXT REFERENCES llm_calls(id),
    created_at TEXT NOT NULL,
    UNIQUE (proposal_id, turn_order)
);

CREATE TABLE limit_checks (                      -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    stage TEXT NOT NULL,                         -- LimitStage
    mandate_version INTEGER NOT NULL,
    inputs_json TEXT NOT NULL,
    results_json TEXT NOT NULL,                  -- one LimitResult per limit
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    max_size REAL NOT NULL,                      -- largest size passing every limit
    created_at TEXT NOT NULL
);

CREATE TABLE decisions (                         -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    mode TEXT NOT NULL,                          -- FundMode
    actor TEXT NOT NULL,                         -- owner id, or the agent for autonomous
    outcome TEXT NOT NULL,                       -- DecisionOutcome
    size REAL,                                   -- null on reject
    reason TEXT,
    exit_triggers_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE orders (                            -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    decision_id TEXT REFERENCES decisions(id),
    ticker TEXT NOT NULL,
    side TEXT NOT NULL,                          -- OrderSide
    quantity REAL NOT NULL CHECK (quantity > 0),
    session TEXT NOT NULL,                       -- fills at this session's close
    created_at TEXT NOT NULL
);

CREATE TABLE fills (                             -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    order_id TEXT NOT NULL REFERENCES orders(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    ticker TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL CHECK (quantity > 0),
    price REAL NOT NULL CHECK (price > 0),       -- the session close plus slippage
    slippage_bps REAL NOT NULL,
    commission REAL NOT NULL,
    session TEXT NOT NULL,
    build_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE nav_snapshots (                     -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    session TEXT NOT NULL,
    cash REAL NOT NULL,
    positions_value REAL NOT NULL,
    nav REAL NOT NULL,
    spy_close REAL,
    drawdown REAL NOT NULL,                      -- fraction from peak, <= 0
    build_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (fund_id, session)
);

CREATE TABLE outcome_reviews (                   -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    decision_id TEXT NOT NULL REFERENCES decisions(id),
    horizon_days INTEGER NOT NULL,
    price_return REAL,                           -- since the fill; price return only (D18)
    spy_price_return REAL,                       -- SPY over the same sessions
    exit_triggers_fired_json TEXT NOT NULL,
    session TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (decision_id, horizon_days)
);

CREATE TABLE ledger_events (                     -- insert-only
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id),
    fund_id TEXT NOT NULL REFERENCES funds(id),
    seq INTEGER NOT NULL,
    event_type TEXT NOT NULL,                    -- LedgerEventType
    ref_kind TEXT,
    ref_id TEXT,
    payload_json TEXT NOT NULL,
    session TEXT,
    prev_hash TEXT,                              -- null only for seq 1
    hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (fund_id, seq)
);

-- --- Insert-only (principle 12). Corrections are new rows. ----------------------------------
-- INSERT OR REPLACE deletes the clashing row without firing DELETE triggers unless
-- recursive_triggers is on, so glint.user.db.connect() turns it on for every connection.

CREATE TRIGGER research_reports_no_update BEFORE UPDATE ON research_reports
BEGIN SELECT RAISE(ABORT, 'research_reports is insert-only'); END;
CREATE TRIGGER research_reports_no_delete BEFORE DELETE ON research_reports
BEGIN SELECT RAISE(ABORT, 'research_reports is insert-only'); END;

CREATE TRIGGER claims_no_update BEFORE UPDATE ON claims
BEGIN SELECT RAISE(ABORT, 'claims is insert-only'); END;
CREATE TRIGGER claims_no_delete BEFORE DELETE ON claims
BEGIN SELECT RAISE(ABORT, 'claims is insert-only'); END;

CREATE TRIGGER mandates_no_update BEFORE UPDATE ON mandates
BEGIN SELECT RAISE(ABORT, 'mandates is insert-only'); END;
CREATE TRIGGER mandates_no_delete BEFORE DELETE ON mandates
BEGIN SELECT RAISE(ABORT, 'mandates is insert-only'); END;

CREATE TRIGGER proposals_no_update BEFORE UPDATE ON proposals
BEGIN SELECT RAISE(ABORT, 'proposals is insert-only'); END;
CREATE TRIGGER proposals_no_delete BEFORE DELETE ON proposals
BEGIN SELECT RAISE(ABORT, 'proposals is insert-only'); END;

CREATE TRIGGER agent_turns_no_update BEFORE UPDATE ON agent_turns
BEGIN SELECT RAISE(ABORT, 'agent_turns is insert-only'); END;
CREATE TRIGGER agent_turns_no_delete BEFORE DELETE ON agent_turns
BEGIN SELECT RAISE(ABORT, 'agent_turns is insert-only'); END;

CREATE TRIGGER limit_checks_no_update BEFORE UPDATE ON limit_checks
BEGIN SELECT RAISE(ABORT, 'limit_checks is insert-only'); END;
CREATE TRIGGER limit_checks_no_delete BEFORE DELETE ON limit_checks
BEGIN SELECT RAISE(ABORT, 'limit_checks is insert-only'); END;

CREATE TRIGGER decisions_no_update BEFORE UPDATE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions is insert-only'); END;
CREATE TRIGGER decisions_no_delete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions is insert-only'); END;

CREATE TRIGGER orders_no_update BEFORE UPDATE ON orders
BEGIN SELECT RAISE(ABORT, 'orders is insert-only'); END;
CREATE TRIGGER orders_no_delete BEFORE DELETE ON orders
BEGIN SELECT RAISE(ABORT, 'orders is insert-only'); END;

CREATE TRIGGER fills_no_update BEFORE UPDATE ON fills
BEGIN SELECT RAISE(ABORT, 'fills is insert-only'); END;
CREATE TRIGGER fills_no_delete BEFORE DELETE ON fills
BEGIN SELECT RAISE(ABORT, 'fills is insert-only'); END;

CREATE TRIGGER nav_snapshots_no_update BEFORE UPDATE ON nav_snapshots
BEGIN SELECT RAISE(ABORT, 'nav_snapshots is insert-only'); END;
CREATE TRIGGER nav_snapshots_no_delete BEFORE DELETE ON nav_snapshots
BEGIN SELECT RAISE(ABORT, 'nav_snapshots is insert-only'); END;

CREATE TRIGGER outcome_reviews_no_update BEFORE UPDATE ON outcome_reviews
BEGIN SELECT RAISE(ABORT, 'outcome_reviews is insert-only'); END;
CREATE TRIGGER outcome_reviews_no_delete BEFORE DELETE ON outcome_reviews
BEGIN SELECT RAISE(ABORT, 'outcome_reviews is insert-only'); END;

CREATE TRIGGER ledger_events_no_update BEFORE UPDATE ON ledger_events
BEGIN SELECT RAISE(ABORT, 'ledger_events is insert-only'); END;
CREATE TRIGGER ledger_events_no_delete BEFORE DELETE ON ledger_events
BEGIN SELECT RAISE(ABORT, 'ledger_events is insert-only'); END;
