# WT-69 · nebula-fund-views

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M | WT-60, WT-62, WT-63, WT-64 (WT-66 and WT-67 for their panels) | `wt69-nebula-fund-views` | `worktree-wt69-nebula-fund-views` | api 8069 / web 3069 |

**Build with:** Opus 5.5, effort high; switch to Fable 5.2 if the first pass looks generic. **Runtime model spend:** $0 (mock mode and recorded data).

**Goal.** Show Nebula's record honestly: the scorecard against its shadow books, each holding's thesis and what would end it, holding reviews in the agent room, and the lessons waiting for Ishar's approval.

**Owns.** `web/src/components/nebula/` (new), the panels it mounts on `/fund` and `/fund/room` (mount points only; WT-62 and WT-60 own the pages), a lessons queue at `/fund/lessons`, their mocks and MSW handlers, `web/e2e/nebula.spec.ts`, `docs/decisions/WT-69.md`.

**Reads / must not touch.** `docs/nebula/NEBULA.md`, `docs/design/DUNE.md` and `MOTION.md`, `contracts/fund.py` and `contracts/room.py` (scorecard, the WT-64 fields, reviews, theses, lessons), the Dune components. No contract changes. Must not touch: `components/sky/`, `lib/motion/` (WT-58), `web/package.json`.

**Steps**

1. **Scorecard panel on `/fund`.** The fund against SPY, the equal-weight screen and screen-only rules, one line each; the accent only on the fund. Process figures beneath it, and "Too early to tell" while the scorecard says so. The label "Shadow books, not a backtest" on the chart.
2. **Thesis on a holding row.** Expanding a position shows its latest thesis: kill criteria, key unknowns, `p_thesis` and the range labelled "Nebula's estimate", and the next review with its reason.
3. **Reviews in the room.** A hold is one compact row in the debates list and the transcript ("Held ADBE · no new evidence since 2 Dec"), opening to its turn. Trades from reviews look like any debate. No-action debates show their reason code in words.
4. **Lessons queue.** `/fund/lessons`: proposed lessons with the decisions each cites (links to ledger rows), Approve and Retire, and expiry dates. Approval is a deliberate action with a confirm.
5. **Panels arrive as their APIs do.** Steps 2 to 4 render only where the API exists; otherwise the panel is absent, not a stub.

**Done when**

- [ ] Every figure on these panels comes from the API, with its source reachable.
- [ ] Estimates (`p_thesis`, ranges) are labelled as Nebula's estimates wherever they appear (principle 10).
- [ ] Approve and Retire work by keyboard alone.
- [ ] axe clean at 1440 and 390; reduced motion shows final states.

**Tests.** Component tests for the scorecard notices and the estimate labels; e2e for the lessons queue and a hold row.

**Demo.** `make dev` in mock mode: `/fund`, `/fund/room`, `/fund/lessons`.

**Decisions to record.** How a hold row reads; which process figures are shown by default.

**Gotchas.**
- Nothing on these pages may say "not investment advice" or "educational tool" (DUNE.md); the record speaks for itself.
- Autonomous mode isn't reachable; no mode switch here (WT-35).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-69 (nebula-fund-views).
Your brief: docs/worktrees/WT-69-nebula-fund-views.md. Read docs/nebula/NEBULA.md, docs/design/DUNE.md and MOTION.md first.
Estimates are labelled as estimates. Mount panels; don't take over WT-60's or WT-62's pages.
```
