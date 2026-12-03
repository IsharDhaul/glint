# WT-31 · research-calls-ui

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 8 | M | WT-27, WT-29, WT-30 | `wt31-research-calls-ui` | `worktree-wt31-research-calls-ui` | api 8031 / web 3031 |

**Goal.** The research narrative, the Valuation, Filings and Calls tabs, and the calls reader.

**Owns.** `web/src/components/{research,calls}/`, the narrative block it adds to WT-27's Overview tab, the Valuation, Filings and Calls tab contents, `web/src/app/calls/`, `docs/decisions/WT-31.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. WT-29's API, WT-25's API, WT-24's excerpts, WT-28/30's calls API. Must not touch: `web/package.json`, WT-27's frame.

**Stubs waiting for you.** Route stubs from WT-23. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Overview narrative with each claim's source on hover and focus.
2. Valuation: DCF sliders computed by the server, the comps table, the growth today's price implies.
3. Filings: sections, risk headings, customers and expiries, quoted and linked to EDGAR.
4. Calls tab on real companies: "No transcript source yet." The `/calls` area lists the fictional companies with the reader: highlighted spans, history against their own earlier calls, "Fictional" on every screen.

**Done when**

- [ ] Every number on the research page shows its source on hover or focus (fixture test).
- [ ] Fictional content can't render under `/company/` (test).
- [ ] axe is clean in both themes.

**Tests.** Fixture-driven component tests; e2e in mock mode; axe.

**Demo.** `PORT=3031 NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`

**Decisions to record** (`docs/decisions/WT-31.md`). Slider steps (from config ranges); how claims are highlighted.

**Gotchas.** The browser computes no DCF: the server does.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-31 (research-calls-ui).
Your brief: docs/worktrees/WT-31-research-calls-ui.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Fiction never renders under /company/. Every number shows its source.
```
