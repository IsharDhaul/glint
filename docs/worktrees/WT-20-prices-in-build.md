# WT-20 · prices-in-build ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | S–M | WT-18 | `wt20-prices-in-build` | `worktree-wt20-prices-in-build` | api 8020 / web 3020 |

**Goal.** Each build carries daily bars and splits, so the price chart, comparisons and the fund's NAV come from the same build as every other number.

**Owns.** The prices step in `engine/glint/pipeline/` (WT-07's path), `engine/glint/api/routers/prices.py`, synthetic bars through `glint fixtures`, `config/prices.yaml` (new: the `benchmarks:` list; kept out of `thresholds.yaml`, which WT-19 edits in the same wave), tests, `docs/decisions/WT-20.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `prices_daily` and `price_splits` DDL (WT-18, `contracts/db.py`), `engine/glint/contracts/prices.py`, `engine/glint/ingest/prices/store.py` (`net_same_day`). Must not touch: the price provider.

**Stubs waiting for you.** `GET /api/prices/{ticker}?from=&to=` (`routers/prices.py`); the two build tables exist and are empty. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Copy bars for every primary ticker, plus the benchmarks in `config/prices.yaml` (`benchmarks: [SPY]`, with a model and load test), from `~/GlintData/raw/prices/daily/` into `prices_daily`; splits (same-day legs netted) into `price_splits`.
2. `GET /api/prices/{ticker}` returns bars, splits, `as_of` and `build_id`.
3. Synthetic builds include bars, so charts work in mock mode; extend `glint fixtures synthetic` to write the mock JSON into `web/mocks/`.

**Done when**

- [ ] ADBE and SPY closes in the build equal the raw files for every session (fixture test, plus a spot check on a real build).
- [ ] p95 under 150 ms for a year of bars.
- [ ] Warm refresh time recorded; target under one extra minute.

**Tests.** Fixture bars round-trip; split netting; a perf test (`perf` marker).

**Demo.** `glint refresh --no-download` · `curl -s 'localhost:8020/api/prices/ADBE?from=2026-01-02' | jq '.bars | length'`

**Decisions to record** (`docs/decisions/WT-20.md`). Benchmarks list; whether bars are trimmed to a window; build size added.

**Gotchas.** Closes are unadjusted; splits say how to adjust. Free Massive plan: end-of-day only, never today.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-20 (prices-in-build).
Your brief: docs/worktrees/WT-20-prices-in-build.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Hand-check three ADBE closes and one split against the raw files.
```
