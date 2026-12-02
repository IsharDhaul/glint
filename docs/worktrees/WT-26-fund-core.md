# WT-26 · fund-core ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 7 | L | WT-20, WT-22 | `wt26-fund-core` | `worktree-wt26-fund-core` | api 8026 / web 3026 |

**Goal.** The paper fund without agents: clock, broker, ledger, positions, NAV, risk and outcome reviews.

**Owns.** `engine/glint/fund/` except `mandate.py` and `limits.py` (including `fund/cli.py`), `engine/glint/api/routers/fund.py`, tests, a synthetic fund history for mocks, `docs/decisions/WT-26.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/fund.py`, `contracts/protocols.py` (`Clock`, `Broker`), the fund tables in `contracts/user.py`, `prices_daily`/`price_splits` (WT-20), `fund/limits.py` (WT-22). Must not touch: `agents/` and `fund/mandate.py`, `fund/limits.py`.

**Stubs waiting for you.** `glint fund init|nav|ledger|replay` (`fund/cli.py`; `run` is WT-33's `agents/cli.py`); `/api/fund`, `/positions`, `/nav`, `/ledger`, `POST /api/fund/init`; the insert-only fund tables. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Clock: system and replay clocks implementing `Clock`. Nothing reads "today" directly.
2. Paper broker implementing `Broker`: an order fills at the next session's close in `prices_daily`, plus slippage from config. No price means a rejection with a reason. Splits adjust quantity and cost. A ticker that stops trading is frozen at its last close and flagged.
3. Ledger: every event appended to `ledger_events` with the previous event's hash. Positions and cash are derived from fills.
4. NAV: one snapshot per session, with SPY alongside; price return only (D18).
5. Risk: exposure by sector and by name, cash, drawdown, annualised volatility, beta against SPY (n/a with a reason below 20 sessions).
6. Outcome reviews at 30 and 90 days: return against SPY since the fill, and which exit triggers fired.
7. Drawdown brake: at −15% from the peak, an event switches the fund to human mode.
8. API and CLI: `glint fund init --capital 1000000`, `glint fund nav`, `glint fund ledger --tail 20`, `glint fund replay`.

**Done when**

- [ ] On every replayed session: NAV equals cash plus the sum of quantity × close; fills happen only at session closes; cash never goes negative; the hash chain verifies.
- [ ] A replay over fixture prices matches a hand-checked spreadsheet for three sessions.
- [ ] A split between entry and today leaves NAV unchanged (test).

**Tests.** Invariant tests over replays; spreadsheet replay; split test; insert-only enforcement is already tested by WT-18.

**Demo.** `glint fund init --capital 1000000` · `glint fund replay` · `glint fund ledger --tail 20`

**Decisions to record** (`docs/decisions/WT-26.md`). Hash function and payload canonicalisation; session calendar source; rounding of quantities.

**Gotchas.** The ledger is append-only (principle 12): corrections are new events. Paper only (principle 14).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-26 (fund-core).
Your brief: docs/worktrees/WT-26-fund-core.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Write the invariants first. Hand-check three replayed sessions in a spreadsheet.
```
