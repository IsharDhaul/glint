# WT-34 · fund-ui ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 9 | L | WT-23, WT-26, WT-33 | `wt34-fund-ui` | `worktree-wt34-fund-ui` | api 8034 / web 3034 |

**Goal.** The dashboard, the fund page, the ledger and the agent room on screen.

**Owns.** `web/src/app/page.tsx` (the dashboard replaces the redirect), `web/src/app/{fund,room,settings}/`, `web/src/components/{dashboard,fund,room}/`, their e2e specs, `docs/decisions/WT-34.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. WT-26 and WT-33 APIs, WT-12's `/api/me/layout`, WT-21's `/api/usage`, WT-23's kit. Must not touch: `web/package.json`, the mode controls (WT-35).

**Stubs waiting for you.** Route stubs from WT-23. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Dashboard: NAV against SPY, headline figures, the screen-to-position funnel, real agent activity, screen leaders, watchlist; panels rearranged by drag and saved per owner.
2. Fund: positions with sparklines, exposure bars with limit lines, drawdown, risk figures, and ledger rows that open to show who proposed, why, what risk said and the outcome.
3. Agent room: turns as they arrive, a conviction meter labelled as the agents' opinion, mandate checks, approve and reject, one fill moment.
4. Settings: theme, the mandate editor (a change makes a new version), month-to-date model spend against the budget.
5. Milestones that measure skill, not luck: the first 90-day review, a full quarter ahead of SPY, an exit trigger that did its job. Nothing for a green day.
6. First run, in three steps: run a preset, open a company, start the fund with $1,000,000 and the default mandate.

**Done when**

- [ ] Playwright in mock mode covers approve, reject, resize and the first run.
- [ ] Every figure on these pages comes from the API; the browser does no NAV arithmetic.
- [ ] Reduced motion is respected, and axe is clean in both themes.

**Tests.** Playwright mock mode; axe; reduced-motion checks.

**Demo.** `PORT=3034 NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`

**Decisions to record** (`docs/decisions/WT-34.md`). Panel defaults; milestone definitions.

**Gotchas.** No fake live ticking (PLAN.md §4.9). The conviction meter is labelled as opinion.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-34 (fund-ui).
Your brief: docs/worktrees/WT-34-fund-ui.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
The browser does no NAV arithmetic. Every figure comes from the API.
```
