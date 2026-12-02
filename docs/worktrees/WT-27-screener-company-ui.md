# WT-27 · screener-company-ui

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 7 | L | WT-12, WT-19, WT-20, WT-23 | `wt27-screener-company-ui` | `worktree-wt27-screener-company-ui` | api 8027 / web 3027 |

**Goal.** The screener on the new shell with the audit fixed, saved screens, and a company page built around a price chart.

**Owns.** `web/src/app/page.tsx` (the redirect), `web/src/app/screener/`, `web/src/app/saved/`, the frame, Overview tab and Sources tab of `web/src/app/company/[ticker]/`, `web/src/components/{screener,company}/`, their e2e specs, `docs/decisions/WT-27.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. WT-23's kit and charts, WT-12's API, WT-20's prices, `explore/` section 1 (the audit). Must not touch: `web/package.json`.

**Stubs waiting for you.** Route stubs from WT-23. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Move the screener to `/screener` and redirect old links (D20).
2. Fix every audit item in `explore/` section 1: the sieve running off the edge, stacked tooltips, cut-off filter names, the unexplained score, SEC suffixes, raw validation messages, the cumulative "Include (n)" counts, dates in Plex.
3. Saved screens and watchlists on WT-12's API.
4. Company page: price chart with ranges, comparison against SPY or a peer, filing pins, drag to measure a move; tabs for Overview, Valuation, Filings, Calls and Sources. Overview shows business quality with sector percentiles, flags and key metrics in order of importance. History as small multiples with plain titles, only for series with at least three points. Filing numbers move to the Sources tab.
5. Ticker hover previews and display names everywhere.

**Done when**

- [ ] Each audit item has a test or a before-and-after screenshot in the PR.
- [ ] Links shared from v0.1 open the same screen.
- [ ] SPEC §5.10's budgets hold, and axe is clean in both themes.

**Tests.** Redirect tests from v0.1 URLs; e2e for saved screens; axe both themes.

**Demo.** `PORT=3027 NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`

**Decisions to record** (`docs/decisions/WT-27.md`). Redirect rules; tab order; which history series show.

**Gotchas.** URL state stays as it is: shared links must keep working (PLAN.md §10).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-27 (screener-company-ui).
Your brief: docs/worktrees/WT-27-screener-company-ui.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Every audit item gets a test or a screenshot. v0.1 links must keep working.
```
