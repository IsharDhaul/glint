-- USER_SCHEMA_VERSION 3 (CONTRACT PR for WT-63): a run keeps its rank order, so the scorecard's
-- screen-only shadow book can enter the top names by rank without re-running a screen on a past
-- build (docs/nebula/NEBULA.md N2).
-- ranked_json: {"v": 1, "ranked": bool, "rows": [{"cik", "ticker", "rank", "score"}, ...]},
-- rows in rank order (1 = best), every passing name with a rank score; names without one (too
-- little factor coverage) are in tickers_json only. "ranked" is false for a screen with no rank
-- block. NULL: a run stored before this migration, whose rank order was never kept.
ALTER TABLE screen_runs ADD COLUMN ranked_json TEXT;
