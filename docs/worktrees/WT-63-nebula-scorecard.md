# WT-63 · nebula-scorecard ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M | — (engine only) | `wt63-nebula-scorecard` | `worktree-wt63-nebula-scorecard` | api 8063 / web 3063 |

**Build with:** Opus 5.5, effort high. **Runtime model spend:** $0 (no model calls).

**Goal.** Measure whether Nebula adds anything over its own screen. The fund is compared with SPY, with an equal-weight copy of the screen, and with plain screen-only rules, and its process is scored: turnover, holding time, abstentions, calibration and cost. Everything is computed in code, on read.

**Owns.** `engine/glint/scorecard/` (new), `config/scorecard.yaml` (new), the one line in `engine/glint/fund/cli.py` that registers `glint fund scorecard` (rebase after WT-54's second PR, which also edits that file), the scorecard mock written by `glint fixtures synthetic`, `engine/tests/scorecard/`, `docs/decisions/WT-63.md`. Contract changes through README §8.6: the `Scorecard` model in `contracts/fund.py` and a `GET /api/fund/scorecard` stub, in a `CONTRACT:` PR first.

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N1, N2), `PLAN.md` §2 (D6, D18), §9.2 (no backtests until WT-14), `engine/glint/fund/` (book, broker, prices, reviews, limits as a library), saved-screen runs in `user.sqlite`, `llm_calls`. Must not touch: the ledger and every fund table (principle 12; nothing here writes), the mandate checker, `agents/`.

**Steps**

1. **Contract.** `Scorecard` (books, metrics, notices, each value with a null reason) and the route stub, through §8.6.
2. **Shadow books, on read.** Three books from the fund's inception session to the latest build, on the fund's own rules: fills at the next close (D6), the mandate's slippage and commission, price return only (D18).
   - **SPY:** reuse the fund's SPY series.
   - **Equal-weight screen:** the saved screens' results as stored at each run, held in equal weight, rebalanced on the first session of each month (day in config).
   - **Screen-only rules:** the top `top_n` names by rank enter; a name leaves when it falls below `exit_rank`; sizes go through `fund.limits` as a pure function, with the mandate's turnover cap.
   Use only screen runs dated on or before each session (N2). A session with no run carries the last one forward, and the scorecard says so.
3. **Process metrics.** Weekly turnover from fills; average holding sessions; debates by outcome (approved, resized, rejected, blocked, withheld, and no action once WT-64 lands); orders the checker cut; withheld-turn rate; dollars per decision and per month from `llm_calls`.
4. **Calibration.** Until WT-64: conviction in buckets against the share of matured decisions that beat SPY at the review horizon, labelled "conviction is not a probability". After WT-64: the Brier score of `p_thesis` against the same outcome, beside the score of always answering 0.5. Write the function once; WT-67 reuses it.
5. **Honesty notices.** Under `min_sessions` (config) the scorecard shows returns but no Sharpe or Sortino. Under 20 matured decisions or 90 days, it carries the notice "Too early to tell". Show the approximate standard error of any annualised Sharpe (about 1 / √years).
6. **CLI, route and mock.** `glint fund scorecard [--json]`, the route filled, the synthetic mock in `web/mocks/` for WT-69.

**Done when**

- [ ] Hand-computed shadow-book returns on a replay scenario (two screens, a split, a month boundary) match to 1e-9.
- [ ] A test proves a screen run dated after a session is never used for that session.
- [ ] Every metric is a value or `null` with a reason code; nothing is filled in.
- [ ] `glint fund scorecard` on the real fund prints the ADBE decision's books and notices (output in the PR).
- [ ] Nothing writes to `user.sqlite` (test with a read-only connection).

**Tests.** Replay-scenario books; the no-look-ahead test; notices at the thresholds; Brier score on a planted set; owner scoping.

**Demo.** `glint fund scorecard`; `curl -s localhost:8063/api/fund/scorecard | jq .notices`

**Decisions to record** (`docs/decisions/WT-63.md`). `top_n`, `exit_rank`, rebalance day, `min_sessions`; how a deleted saved screen counts.

**Gotchas.**
- Shadow books aren't backtests: they start at inception and move forward with the fund (PLAN.md §9.2). Label them "shadow books" everywhere.
- Fractions everywhere (0.15), and price return only.
- With one decision on record, almost every metric is "too early"; that is the correct output.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-63 (nebula-scorecard).
Your brief: docs/worktrees/WT-63-nebula-scorecard.md. Read docs/nebula/NEBULA.md and PLAN.md §2 and §9.2 first.
Nothing here writes to user.sqlite or calls a model. Contract PR first.
```
