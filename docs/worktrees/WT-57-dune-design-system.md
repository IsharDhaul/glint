# WT-57 · dune-design-system ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | L | — | `wt57-dune-design-system` | `worktree-wt57-dune-design-system` | api 8057 / web 3057 |

**Goal.** Every page takes the Dune palette, type and wording by changing tokens and shared parts, not pages. The forest is gone; a still sky stands in until WT-58 makes it move.

**Owns.** `web/src/app/tokens.css`, `web/src/app/globals.css`, `web/src/app/layout.tsx` (fonts, metadata, footer), `web/package.json` (only this worktree touches it), `web/public/sky/`, `web/public/forest/` (delete), `web/scripts/grade-sky.py`, `web/src/components/ui/` (Backdrop, PhotoTile, PageHeader, Wordmark and the kitchen sink), `web/src/components/layout/TopBar.tsx`, `nav.ts`, the disclaimer strings listed in step 5, the palette constants in `engine/glint/pitch/deck.py` and its tests, the one line in `CLAUDE.md` named in step 5, `docs/decisions/WT-57.md`.

**Reads / must not touch.** `docs/design/DUNE.md` (§2 decisions, §3 tokens, §4 type, §6 assets), `docs/design/HANDOFF.md` (what stays), the mock canvas. Must not touch: page components beyond what a token or shared part changes, `web/src/components/home/` (WT-59), `components/room/` (WT-60), anything under `components/sky/` (WT-58).

**Steps**

1. **Tokens.** Replace the Night values in `tokens.css` with DUNE.md §3. Keep every role name. Add `--down` as red and check no chart reads the accent for direction.
2. **Type.** Add Schibsted Grotesk (self-hosted, variable). Remove Fraunces. Display sizes use `cqw` with the clamps in DUNE.md §4; set `container-type: inline-size` on the page shell.
3. **Sky, still.** Grade and commit the four images (`web/scripts/grade-sky.py`, sources and credits in DUNE.md §6). `Backdrop` draws the Cliffs behind page headers at 0.14 with a top and bottom fade, plus a CSS star field. `PhotoTile` loses its photo and becomes a plain card. Delete `web/public/forest/` and the Unsplash credits.
4. **Shell.** Top bar: Screener, Research, Pitches, Fund, Library, then Settings and a primary "Ask Nebula" that goes to `/`. Footer: wordmark, "Sky: NASA, ESA, CSA, STScI, JPL-Caltech", Metrics, Library, Settings.
5. **Wording (D6).** Remove "Educational tool. Not investment advice." and "Paper money only" from: the web UI (`layout.tsx`, `TopBar`, `Home`, `FundPage`, `ResearchReport`, `PitchCanvas`, `content/methodology.ts`), the deck (`pitch/deck.py`), the CLI help and footers (`engine/glint/cli.py`, `valuation/cli.py`, `research/cli.py`), the API description (`api/app.py`), the build report (`pipeline/report.py`), and the closing line of the Principles section in `CLAUDE.md`. Update the tests that assert them. Keep: "Illustrative sample", "Fictional company", "Synthetic build" (D7), and "paper fund" where it names the feature ("Start the paper fund").
6. **Deck.** `deck.py` palette to the paper row of DUNE.md §3: sand ground, dark ink, `#7A4E2A` and `#C98A52`. Fonts unchanged.
7. **Names.** "Nebula" wherever the UI names the agent; "Spark" for the fast model. No model ids in copy.
8. Kitchen sink shows the new tokens, type scale and the still sky. Before and after screenshots of every route in the PR.

**Done when**

- [ ] No raw colour and no forest asset left (`rg -n "forest|Fraunces|unsplash" web/src web/public` is empty).
- [ ] `rg -n "Not investment advice|Educational tool" .` returns only `docs/` history.
- [ ] Contrast test passes for every text and surface pair; axe clean at 1440 and 390.
- [ ] `make check` and `make e2e` green; the deck test opens a PowerPoint with the new palette.
- [ ] Usage terms of each sky image recorded.

**Tests.** Token contrast test; a test that no component imports a forest photo; deck palette test; e2e shell spec (nav items, footer line, no disclaimer).

**Demo.** `make dev-web` with `NEXT_PUBLIC_GLINT_MOCK=1`, then every route in the top bar.

**Decisions to record** (`docs/decisions/WT-57.md`). Image terms and credits; whether the methodology page keeps one factual sentence saying the fund trades no real money (principle 14 is behaviour and stays either way); any token that needed a second value for contrast.

**Gotchas.** `mix-blend-mode: screen` needs the ground behind it, not a transparent parent. Up is blue and down is red: copper never means direction. The Calls nav item is WT-61's to remove; if 61 has not merged, leave it.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-57 (dune-design-system).
Your brief: docs/worktrees/WT-57-dune-design-system.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
Change tokens and shared parts only. If a page needs its own edit to look right, list it for WT-62 instead.
```
