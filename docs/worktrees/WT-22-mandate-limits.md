# WT-22 · mandate-limits

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | S | WT-18 | `wt22-mandate-limits` | `worktree-wt22-mandate-limits` | api 8022 / web 3022 |

**Goal.** The written mandate and the pure function that enforces it.

**Owns.** `engine/glint/fund/mandate.py`, `engine/glint/fund/limits.py`, `engine/glint/api/routers/mandate.py`, values in `config/mandate.yaml`, `engine/tests/fund/test_limits*.py`, `docs/decisions/WT-22.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/fund.py` (`MandateLimits`, `LimitResult`), `contracts/enums.py` (`LimitId`, `LimitStage`), `contracts/config.py` (`MandateConfig`), the `mandates` and `limit_checks` tables. Must not touch: the rest of `engine/glint/fund/` (WT-26).

**Stubs waiting for you.** `GET|PUT /api/fund/mandate` (`routers/mandate.py`); `config/mandate.yaml` with `stale_price_max_sessions: null` to set. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. The mandate comes from config and is versioned per fund. A change is a new version.
2. `check(book, proposal, prices, mandate, stage)` returns one result per limit (value, threshold, pass, a sentence for the UI) and the largest size that passes all of them.
3. Limits: single name, sector, cash floor, order size against average daily dollar volume, daily turnover, no shorts, no trading on stale prices, no new positions while the drawdown brake is on.

**Done when**

- [ ] Property tests: for random books and proposals, an order filled at the checked size never breaks a limit, and the reported maximum is the largest passing size to 0.01 percentage points.
- [ ] Each result reads as a sentence: "Technology would be 37.7% against a 35% limit."
- [ ] `stale_price_max_sessions` is set in config with a decision line.

**Tests.** Hypothesis-style property tests (add the dependency through the PR note if needed); one test per limit.

**Demo.** `uv run pytest tests/fund -q`

**Decisions to record** (`docs/decisions/WT-22.md`). The stale-price limit; how the maximum size is searched; rounding.

**Gotchas.** `check` is pure: no clock, no database, no network. It runs at proposal time and again at decision time (principle 11).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-22 (mandate-limits).
Your brief: docs/worktrees/WT-22-mandate-limits.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Limits are code (principle 11). No prompt or setting may override `check`.
```
