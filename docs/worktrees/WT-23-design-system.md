# WT-23 · design-system

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | L | WT-18 | `wt23-design-system` | `worktree-wt23-design-system` | api 8023 / web 3023 |

**Goal.** Night and Assay tokens, the app shell, the component kit and chart wrappers. Today's pages move onto the shell with their behaviour unchanged. The first web worktree after v0.1.0.

**Owns.** `web/src/app/layout.tsx`, `web/src/app/globals.css`, `web/src/components/{ui,layout,charts}/`, `web/src/lib/tokens*`, stub pages for every new route, restyling (no behaviour change) of the existing pages it moves onto the shell, `web/package.json` and its lockfile, `docs/DESIGN.md`, `docs/design-direction.md`, `docs/decisions/WT-23.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `explore/mockups/` (the reference), PLAN.md §4.9, `Theme` in `contracts/enums.py`. Must not touch: engine code, URL state behaviour.

**Stubs waiting for you.** None in the engine; you create the web route stubs for WT-27, WT-31, WT-32, WT-34.

**Steps**

1. Tokens for both themes, taken from the mockups; `tokens.test.ts` checks both.
2. Type as in PLAN.md §4.9: Atkinson Hyperlegible Next for words, IBM Plex Sans tabular for numbers and dates, Plex Mono for accessions and ids.
3. Shell: top band with ⌘K, left rail (Dashboard, Screener, Research, Calls, Pitches, Fund, Agent room), as-of line, stub pages naming their worktree.
4. Kit: panel, table styles, tabs, single popover, ticker hover preview, skeleton, empty and error states, Real / Illustrative / Fictional labels, count tick, reduced-motion handling.
5. Charts: a price chart on Lightweight Charts with the attribution logo on; visx sieve, histogram, percentile tick, meter and sparkline; a drag-to-rearrange grid on dnd-kit.
6. Every web dependency the later web worktrees need.

**Done when**

- [ ] axe finds nothing on any page, in both themes, at 1440 and 390 wide.
- [ ] Contrast tests pass for both themes.
- [ ] Existing unit and Playwright tests pass with URLs unchanged.
- [ ] The kitchen-sink page shows every component in both themes.

**Tests.** `tokens.test.ts`; axe in Playwright for both themes at two widths; the existing suites unchanged.

**Demo.** `PORT=3023 NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`, then the kitchen-sink page

**Decisions to record** (`docs/decisions/WT-23.md`). Every token value with its source mockup; every dependency added and why.

**Gotchas.** Only one web worktree may touch `package.json` (PLAN.md §4.9): add everything later worktrees need now. Night is the default. Recharts goes only once nothing uses it (D12).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-23 (design-system).
Your brief: docs/worktrees/WT-23-design-system.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
The mockups in explore/mockups/ are the reference. No behaviour changes to existing pages.
```
