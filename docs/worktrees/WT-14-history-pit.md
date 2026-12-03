# WT-14 · history-pit

> **Deferred by PLAN.md §9.2 (2 Dec 2026).** Kept for reference; revisit at the milestone named below.

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| deferred | M | WT-26, M8 | `wt14-history-pit` | `worktree-wt14-history-pit` | api 8014 / web 3014 |

**Goal.** **Rescoped (PLAN.md §9.2).** Compute metrics as of past dates from `financials.first_filed_value` / `first_filed_date` and the snapshot archive; research delisted companies. Required before any backtest result appears in the UI. Then a backtest engine and `Signal` implementations (`engine/glint/contracts/protocols.py`). The paper fund's own record is not a backtest.

**Owns.** `engine/glint/history/` (new), `engine/glint/backtest/` (new), their CLI and router (added through §8.6), tests, `docs/decisions/WT-14.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `engine/glint/contracts/protocols.py` (`Signal`, `Clock`), `financials` first-filed columns, `~/GlintData/raw/snapshots/`. Must not touch: the fund's ledger.

**Stubs waiting for you.** None yet: register the CLI sub-app and router through the contract protocol.

**Steps**

1. As-of financials: for a date, the latest value whose `first_filed_date` (or `filed`) is on or before it.
2. Metrics as of a date from those financials and the prices then.
3. Delisted companies: which CIKs left the universe and when, from the snapshot archive.
4. A backtest engine over `Signal.score(as_of, universe)` with the replay clock.

**Done when**

- [ ] A metric computed as of a past date uses no value filed after that date (property test).
- [ ] A backtest includes companies that later delisted (test).
- [ ] No backtest result is shown in the UI before both of the above pass.

**Tests.** Fixture filings with restatements; a planted look-ahead value must be ignored.

**Demo.** (defined when the worktree starts)

**Decisions to record** (`docs/decisions/WT-14.md`). Which date counts as public (filed vs accepted); survivorship handling.

**Gotchas.** Point-in-time is half there: three snapshot dates exist (from 30 Oct). Don't promise more history than the archive holds.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-14 (history-pit).
Your brief: docs/worktrees/WT-14-history-pit.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Deferred. Point-in-time first; no backtest result reaches the UI until the look-ahead tests pass.
```
