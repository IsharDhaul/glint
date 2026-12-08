# WT-62 · dune-rollout

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | L | WT-57, WT-58 | `wt62-dune-rollout` | `worktree-wt62-dune-rollout` | api 8062 / web 3062 |

**Goal.** Every page that is not Home or the agent room matches its artboard: titles, sizes, wording and the pieces that were forest-shaped. Then one pass that proves the whole product holds together.

**Owns.** `web/src/components/{research,filing,pitch,library,saved,settings,screener,company,fund,lab}/` and their routes, mocks and e2e specs, `docs/decisions/WT-62.md`. Not: `components/home/` (WT-59), `components/room/` (WT-60), `components/sky/` and `lib/motion/` (WT-58), `components/calls/` (hidden, WT-61). Coordinate with WT-55 on `/fund` and `/screener`: whichever starts second rebases.

**Reads / must not touch.** The eleven artboards, `docs/design/DUNE.md` §4 and §5, `docs/design/MOTION.md` §5 (the generic "header then body" acts), §12, §13. No contract changes.

**Steps**

1. **Titles and leads** per artboard: "Saved screens", "Every metric, defined.", "Twelve starting screens", "Library", "Settings", "Adobe annual report", "Adobe, long". Page h1 at the new display size; eyebrow lines that repeat the title are removed.
2. **Research report.** The growth-rings chart becomes a constellation: one star per fiscal year, left to right; height is revenue; a bigger star is a faster year; the latest year in the accent with its label. Revenue and growth come from the API, drawn with visx. The table beside it stays. The contents rail loses its rings line.
3. **Annual report.** Section labels in plain words: Business, This year, Income, Revenue, Cash, Risks, Details. The two photo bands and strips go. "74% of revenue is one business" replaces the river line. The flow chart's legend names the accent ("Copper is what the owners keep").
4. **Pitch.** Slide preview in the paper palette (it must match the deck from WT-57). The print layout keeps working.
5. **Library and the rest.** Library tiles are plain cards with a count, a title and one line. Presets, Metrics, Saved, Settings: wording only.
6. **Screener list and detail.** Header on the sky; no new interaction (the table is the point). Fund page: same.
7. **Motion on these pages.** Cards use `<Reveal>`. The primary card of each page registers with `useSkyFocus`. No tilt and no growth outside Home.
8. **Hardening.** Every route in mock mode and on a real build: axe at 1440 and 390, keyboard-only flows, reduced motion, no console errors, no model call on load, the perf test on the three heaviest pages. Before and after screenshots of every route.

**Done when**

- [ ] Each route matches its artboard side by side (screenshots in the PR).
- [ ] `rg -n "ring|river|fog|grove|canopy|seed|root" web/src --iglob '*.tsx'` finds no user-facing forest wording.
- [ ] The constellation's values equal the table's for three companies, checked by hand against the filing (README §8.2 rule 9).
- [ ] The hardening list in step 8 passes; results table in `docs/decisions/WT-62.md`.

**Tests.** Constellation scale and point placement (unit); updated e2e per page; the no-forest-wording test; perf marker on Research, Annual report and Screener.

**Demo.** `make dev` on a real build: `/research/ADBE`, `/research/ADBE/filing`, `/pitches/ADBE`, `/library`.

**Decisions to record** (`docs/decisions/WT-62.md`). Anything in an artboard that could not be built as drawn, and what shipped instead; hardening results.

**Gotchas.** The mock's constellation plotted the old ring radii; the app plots revenue. IFRS and US-GAAP names are not ranked side by side (principle 7): the chart is per company, so this only matters for Compare. Calls pages are hidden, not restyled.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-62 (dune-rollout).
Your brief: docs/worktrees/WT-62-dune-rollout.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
Match the artboards. No tilt or growth outside Home.
```
