-- USER_SCHEMA_VERSION 2 (WT-12, CONTRACT PR): what a run needs for "entered and left since
-- the last run" with the filter responsible and its before/after values.
-- screen_hash: sha256 of the canonical screen JSON the run used ('' for rows from before this).
-- detail_json: per-company filter states; WT-12 keeps it on the latest two runs per screen.
-- diff_json: the ScreenRunDiff against the previous run, kept for good.
ALTER TABLE screen_runs ADD COLUMN screen_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE screen_runs ADD COLUMN detail_json TEXT;
ALTER TABLE screen_runs ADD COLUMN diff_json TEXT;
CREATE INDEX screen_runs_by_screen ON screen_runs (owner_id, screen_id, run_at);
