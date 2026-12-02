# WT-12 · saved-screens

> **Rescoped by PLAN.md (2 Dec 2026).** The v0.1 brief (`user.duckdb`, web UI) is replaced by this one: `user.sqlite` with owner ids, no web work.

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | M | WT-18 | `wt12-saved-screens` | `worktree-wt12-saved-screens` | api 8012 / web 3012 |

**Goal.** The original WT-12 (saved screens, run history, entered and left since the last run, watchlists, JSON import and export), on `data/user.sqlite` with owner ids, plus dashboard layouts, owner settings and backup. **No web work:** the UI comes in WT-27.

**Owns.** `engine/glint/user/` except `db.py` and the applied migrations (you may add new numbered migrations through §8.6), `engine/glint/user/cli.py`, `engine/glint/api/routers/saved.py`, `engine/glint/api/routers/me.py`, tests, `docs/decisions/WT-12.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `engine/glint/user/db.py` and `migrations/0001_initial.sql` (WT-18: the tables exist already), `engine/glint/contracts/user.py`, `engine/glint/contracts/api.py` (saved-screen and watchlist bodies), `engine/glint/contracts/me.py`, `engine/glint/api/owner.py`. Must not touch: `engine/glint/pipeline/`, any `web/` path, applied migrations.

**Stubs waiting for you.** `glint user backup` (`user/cli.py`); `/api/screens…`, `/api/watchlists…` (`routers/saved.py`); `/api/me`, `/api/me/settings`, `/api/me/layout` (`routers/me.py`). WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. **First, the test:** a full refresh (synthetic) leaves `user.sqlite` byte-identical and never opens it. Write it before anything else.
2. Repositories for `saved_screens`, `screen_runs`, `watchlists`, `watchlist_items` and `layouts`. Every query filters by `owner_id` from `CurrentOwner`.
3. CRUD for saved screens (save, rename, delete, duplicate) and watchlists (add, remove, note).
4. Run history: run every saved screen on a new build (or on demand) and store tickers and counts per `build_id`.
5. Diff: entered and left since the previous run, each with the filter whose state changed and the before and after values.
6. JSON import and export of saved screens.
7. `/api/me`, `GET|PUT /api/me/settings` (theme in `owners.settings_json`), `GET|PUT /api/me/layout`.
8. `glint user backup`: SQLite's backup API, a dated copy in `~/GlintData/backups/`.

**Done when**

- [ ] A full `glint refresh` leaves `user.sqlite` untouched (test, written first, plus a manual check).
- [ ] The diff names the filter responsible for each entry and exit.
- [ ] Export then import of a saved screen round-trips.
- [ ] Every repository query filters by owner (test with two owners).
- [ ] `glint user backup` writes a dated copy that opens and passes `PRAGMA integrity_check`.

**Tests.** Repository tests on a temp `user.sqlite`; owner scoping with a second owner row; the refresh-never-touches test; API tests for every route.

**Demo.** `glint user backup` · `curl -s localhost:8012/api/me` · `curl -s localhost:8012/api/screens`

**Decisions to record** (`docs/decisions/WT-12.md`). How run history is triggered (on swap or on demand); the diff's shape; backup retention.

**Gotchas.** `user.sqlite` is WAL: copy it with the backup API, never `cp`. Insert-only triggers don't apply to these tables, but never delete a user's data without a confirmation in the API contract.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-12 (saved-screens).
Your brief: docs/worktrees/WT-12-saved-screens.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
User data must survive every rebuild and every migration. Write the "refresh doesn't touch user.sqlite" test first.
```
