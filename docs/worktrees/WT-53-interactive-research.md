# WT-53 · interactive research and detail

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 11 | M–L | WT-25, WT-29, WT-44, WT-45 (all merged) | `wt53-interactive` | `worktree-wt53-interactive` | api 8053 / web 3053 |

**Goal.** Build what milestone M7 still lacks on the research and detail pages: drag the DCF, ask for a report, read metric panes against the price, add a company to a watchlist from its page. These were in the superseded WT-27 and WT-31 briefs and were left out of WT-44 and WT-45 (their decisions files list them under "Not built").

**Owns.** `web/src/app/research/[ticker]/` (not `filing/`), `web/src/app/screener/[ticker]/`, the components only these pages use, their mock handlers and mocks, `docs/decisions/WT-53.md`; in the synthetic generator (`engine/glint/fixtures/`), only the `fcf` and `diluted_shares` inputs the mock DCF needs.

**Reads / must not touch.** `PLAN.md` §3, §4.9, the WT-25, WT-27 and WT-31 briefs (§5.2); `docs/design/HANDOFF.md` §2 (motion), §5 (Research report, Screener detail); `docs/decisions/WT-25.md`, `WT-44.md`, `WT-45.md`. Must not touch the engine beyond the synthetic inputs above. If a route lacks something, write a CONTRACT request (README §8.6) and stop that step.

**Routes you use (all exist).** `POST /api/valuation/{ticker}/dcf`, `GET /api/valuation/{ticker}/comps`, `POST /api/research/{ticker}` (returns a job), `GET /api/jobs/{job_id}`, `GET /api/usage`, `GET /api/prices/...`, `GET/POST /api/watchlists`, `POST /api/watchlists/{id}/items`.

**Steps**

0. **Give the mock DCF a value.** Today `web/mocks/valuation_dcf.json` is MISSING_INPUT for all 25 companies (`fcf_ttm`). Add synthetic `fcf` and `diluted_shares` to the synthetic build and regenerate the mock with `glint fixtures synthetic`, so the sliders have something to drive.
1. **Valuation sliders** on the research report: growth, discount rate, terminal growth, years, each limited to the ranges in `config/` (from WT-25). The server computes: debounce (WT-25's hand-off), show the value, the reverse-DCF implied growth and the inputs with their sources. A slider value is the user's choice, drawn in `hand` violet and labelled as a choice (principle 10). Reset to config defaults. Beside them, the comps table and the price-implied growth from `/api/valuation/{ticker}/comps` and the reverse DCF: nothing in the web app calls `/api/valuation` yet. If you want a note beside implied growth (`implied_growth_note`, WT-25's hand-off), it is a CONTRACT change (§8.6). `Unit` gets no shares member: format share counts with the existing helper.
2. **Generate report** button: shows the cost estimate and month-to-date spend from `/api/usage` before it starts, then the job's progress, then the report. With no key or no budget, say why and offer the plain report. Never call on page load.
3. **Metric panes on the price crosshair** (screener detail): revenue, margin, ROIC and P/E panes sharing one crosshair with the price-against-SPY chart, each value at its period end with its source; a missing value shows "—" with its reason.
4. **Add to watchlist** from the company's page (detail and report): choose a list or make one; keyboard shortcut W (HANDOFF §5).

**Done when**

- [ ] Dragging a slider changes the DCF value from the server, with a debounce, the inputs' sources visible, and the user's choices labelled.
- [ ] Generate shows cost first, runs as a job and is never triggered by loading a page (test).
- [ ] Panes share the crosshair; nulls show their reason.
- [ ] W adds to a watchlist from either page; the Saved page shows it.
- [ ] Works in mock mode and on a real build; axe clean at 1440 and 390; keyboard-only flows; reduced motion shows final states; before-and-after screenshots.

**Tests.** Vitest for the slider state and debounce; Playwright for each flow, including "no model call on load"; a mock DCF response recorded from the engine, not written by hand.

**Demo.** `/research/ADBE`: drag the discount rate, then Generate; `/screener/ADBE`: move the crosshair, press W.

**Decisions to record.** Slider steps and debounce; how a choice is drawn; pane layout on 390.

**Gotchas.**
- FCF ≤ 0 makes the DCF n/m (WT-25): the sliders must say so, not draw a value.
- `Unit` has no shares type (WT-25 hand-off): don't format share counts as currency.
- WT-52 runs at the same time and may log findings on your pages: pick them up from `docs/decisions/WT-52.md`.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-53 (interactive research and detail).
Your brief: docs/worktrees/WT-53-interactive-research.md. Read PLAN.md §3 and §4.9 and docs/design/HANDOFF.md §5 first.
The server computes every value; no model call on page load; check docs/decisions/WT-52.md for findings on your pages.
```
