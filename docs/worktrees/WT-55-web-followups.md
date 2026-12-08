# WT-55 · fund page and screener follow-ups

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 12 | M | WT-52 (it owns these pages until it merges) | `wt55-web-followups` | `worktree-wt55-web-followups` | api 8055 / web 3055 |

**Goal.** Close the open items from the superseded WT-27, WT-31 and WT-34 briefs and the v0.1.0 known limits that the Lamplight pages didn't cover (audit of 7 Dec 2026). Queued: start when WT-52 merges and a slot is free.

**Owns.** `web/src/app/fund/` (not `room/`), `web/src/app/screener/` (not `[ticker]/`), `web/src/app/calls/`, their components, mocks and mock handlers, `web/playwright.config.ts` and `web/e2e/detail.spec.ts` (step 4), `docs/known-limits.md` rows you close, `docs/decisions/WT-55.md`. Contract changes go through README §8.6.

**Steps**

1. **Fund page.**
   - Ledger rows that open to show who proposed the trade, why, what risk said and the outcome (today: a flat table, `Ledger.tsx`).
   - Volatility and beta. The engine computes them (WT-26.md), but `/api/fund` doesn't carry them: this needs a CONTRACT change.
   - Remove the browser's cash ÷ NAV: take the fraction from the API (principle 10).
   - Sparklines on positions only if the API gives the series; otherwise drop the item and record why.
2. **Screener list.**
   - Shift-click secondary sort (the API supports `sort.then`).
   - "Excluded" split by reason, not one total (principle 6).
   - Show the accounting standard, and warn wherever IFRS and US-GAAP companies sit side by side (principle 7). Today only the Compare sheet warns.
   - Each value's XBRL tag, period and accession in the drawer. This needs a CONTRACT change.
   - The mock CSV export puts `rank` first, as the API does.
3. **Calls.**
   - `non_answer_note` beside `StressRead.non_answer_rate` (CONTRACT); fix its out-of-date description.
   - A web test that fictional content never renders on a real company's page (principle 13).
4. **Mock e2e (from WT-52).**
   - Finding 18 (WT-52.md): `make e2e` starts the web app without `NEXT_PUBLIC_GLINT_API_URL`, so it falls back to `http://localhost:8000`, where a real API may be listening on the main checkout's `user.sqlite`. Set the URL to a dead port in `web/playwright.config.ts` `webServer.env`.
   - The `detail.spec.ts:14` race ("opened from a screen"; release notes, WT-53.md): the test can click a row before the preset's results have loaded. Wait for the results first. Run it repeatedly to show it passes every time (`--repeat-each`).

**Done when**

- [ ] Each item merged, or dropped with a reason in `docs/decisions/WT-55.md`.
- [ ] `docs/known-limits.md` updated for every limit closed.
- [ ] Works in mock mode and on a real build; axe clean at 1440 and 390; keyboard-only flows; before-and-after screenshots.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-55 (fund page and screener follow-ups).
Your brief: docs/worktrees/WT-55-web-followups.md. Read PLAN.md §3 and §6, docs/design/HANDOFF.md and docs/decisions/WT-52.md first.
Contract changes through §8.6; no arithmetic on figures in the browser. Never write to data/user.sqlite.
Also fix two mock e2e items from WT-52 (step 4):
- finding 18: mock e2e defaults the API URL to port 8000, so it can reach a real server;
- the detail.spec.ts:14 race: the test can click a row before the preset's results have loaded.
```
