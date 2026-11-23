# UI upgrade decisions

One dated line per non-obvious choice made while working through `docs/glint-ui-upgrade.md`.

## Phase 0: recon and trust fixes

- 2026-11-22 · The brief was untracked at the repo root; moved to `docs/glint-ui-upgrade.md` so it's versioned with the work.
- 2026-11-22 · Phase 0 ran on branch `ui/phase-0-trust` in its own worktree, because `main` had uncommitted Up-C work (`config/sectors.yaml`, `engine/glint/universe/*`) that this phase shouldn't touch.
- 2026-11-22 · The mock now filters for real. `web/src/mocks/evaluate.ts` re-implements the engine's rules over the mock companies: universe, percent_rank, sector medians, small-peer nulls, missing policy, sequential funnel, near-miss explanation and ranking. Results, near misses and why-passed all come from one evaluation, so they can't disagree. The old seeded sampler (`rng.ts`) is deleted.
- 2026-11-22 · The mock's screen settings (`float_tolerance`, `small_peer_group_min`) ship in `web/mocks/profiles.json` from `config/thresholds.yaml` (principle 8). `MAX_NEAR_MISSES = 25` is repeated from the engine's own code constant.
- 2026-11-22 · Mock mode's universe is the 300 exported companies. `web/mocks/meta.json` universe counts now describe those 300, not the 6,000-row build, so the header count matches the first sieve stage.
- 2026-11-22 · `glint fixtures synthetic` now exports each company's header, flags and history (`profiles.json`, `history.json`), and the mock serves them as they are. The mock invents no flag, filing date or history point.
- 2026-11-22 · Synthetic values are rounded to 6 dp once, at generation, so the build and the mocks hold identical numbers. A history series' newest point is that rounded headline value. Flag evidence carries the exact metric value, not a re-rounded copy.
- 2026-11-22 · `?mock=empty` appends a filter nothing passes (labelled "Empty-results scenario" in the sieve), so the empty state still sits on an honest funnel.
- 2026-11-22 · Mock sources are derived from the header's 10-K and 10-Q dates, with fake accession numbers that link nowhere, so "days since filing", the filing dates and the sources list agree.
- 2026-11-22 · Screen check heading: "Passes all N" or "Passes N of M", plus "Fails <metric names>" when any fail; "Screen check" when the company is outside the screen's universe. With no screen there's nothing to check, so the section is left out. Verdicts roll leaf outcomes up to top-level filters (`lib/screen/check.ts`), because an OR group can pass while a child fails.
- 2026-11-22 · Near-miss distance is displayed in the metric's own unit, computed from value and threshold ("7.5 pp short", "0.4x over", "$120M below the range", "3.0 pts short"). The engine's relative `distance` still orders the list, because pp can't be compared with $. The engine has no `abs()` bug, since distance is only computed for rows that fail. The bad near misses in the review came from the mock sampling passing rows.
- 2026-11-22 · Removed the P0/P1 and "planned" badges from the dictionary and metric picker. `/api/metrics` returns live metrics only, so "planned" never described anything a real-build user could see.
- 2026-11-22 · Registry prose is translated for display by `plainText()` (`lib/labels.ts`): reason codes become words, and § references and config paths are dropped. `config/metrics.yaml`, the API and `docs/metrics.md` keep the precise wording. Rewriting the source text belongs to Phase 4 item 11.
- 2026-11-22 · Null-value tooltips no longer print the reason code (`DERIVED_INPUT` etc.); the plain label and the API's message remain.
- 2026-11-22 · Engine invariants (`engine/tests/api/test_invariants.py`) run on a synthetic build. A real build is checked only when `GLINT_INVARIANTS_DATA_DIR` is set, so tests still never read real data dirs by default.
- 2026-11-22 · `devIndicators: false` hides the Next.js dev badge. The dev overlay's "Insight" pill (a framework security notice) still shows in `next dev` only, never in production builds.
- 2026-11-22 · A worktree needs its own `npm ci`: Turbopack refuses a `node_modules` symlinked from outside the project root.

## Visual standard and Phase 1

- 2026-11-22 · Palette chosen by the user: Forest Green `#1F3D2B` (brand, "kept"), Sand Beige `#E8DCC4` (page ground), Electric Purple `#8B5CF6` (hints). Recorded as the binding "Visual standard" in `docs/glint-ui-upgrade.md`.
- 2026-11-22 · Light theme only (user's call): the dark theme and its toggle are removed in Phase 4.1; screenshots are 1440px and 390px.
- 2026-11-22 · Blue up (`#17508E`), vermilion down (`#9C3118`): green is the brand, so it never means "up". Both always carry a sign and ▲/▼.
- 2026-11-22 · Purple marks only the user's hand (focus, selection, threshold handle, a count their edit changed); never data. `#8B5CF6` is 2.8:1 on `dune`, so no purple fills there; `purple-ink #5B2ED1` when purple must be text.
- 2026-11-22 · Data surfaces are `paper #F6F1E7` on a `sand` page, so tables read crisply instead of "vintage"; `dune #DDCFB2` for headers and hover.
- 2026-11-22 · `line-strong` is `#7A6D50` (not the first draft's `#8F8263`), so control borders clear 3:1 on every surface.
- 2026-11-22 · Caution is ochre `#734600`, kept apart from brand and purple; the synthetic banner is hatched ochre `#D9A441` with ink text, the only ochre fill in the app.
- 2026-11-22 · Type: IBM Plex Sans (UI and numbers, tabular figures) and Plex Mono (formulas, XBRL tags, accessions, build ids only), self-hosted via `@fontsource`. Tickers move from mono to Plex Sans 600.
- 2026-11-22 · Phase 1 delivers one direction ("the assay", `docs/design-direction.md`) on the fixed palette instead of the brief's two.
- 2026-11-22 · Type split (supersedes "Plex for UI" above): Atkinson Hyperlegible Next for words (prose, labels, navigation, home screen, 10-K facts), IBM Plex Sans for numbers, Plex Mono for formulas/tags/accessions. Atkinson was built by the Braille Institute so look-alike characters can't be confused; Plex has compact tabular figures. Fallback if the `@fontsource` package for the Next version is missing: original Atkinson Hyperlegible, logged here.
- 2026-11-22 · Crisp vs soft (user's call): only ticker, price, market cap, the screen's metric values and sieve counts are crisp `ink #16261C`. Everything else read is `ink-soft #344238` (7.8 / 9.4 / 6.9), and meta is `muted`. All tiers stay above 4.5:1.
- 2026-11-22 · `sand-soft #B6B49E` (sand at 75% over forest, 5.7:1) for inactive navigation on the header band; the active item is full sand.
- 2026-11-22 · No font weights below 400; prose 15/24 and ≤ 70 characters wide; labels 13/20.

## Phase 2: handoff spec

- 2026-11-22 · The collapsed histograms are a display bug: the API already bins p1–p99 with the tails in the two end bins, but `Histogram.tsx` draws bins on a linear min–max axis, so a −17,919% minimum stretches one bin across the chart. The spec draws bins at equal widths and labels the end bins as under/overflow. No computation changes.
- 2026-11-22 · Sieve trays are scaled linearly to the universe (not √), with kept / failed / no-data segments, so every tray is read against the same frame.
- 2026-11-22 · Near misses group by failed filter and sort by gap in the metric's units within a group; across groups they keep the engine's relative order, since pp and $ can't be ranked together.
- 2026-11-22 · Non-interactive pills (flag count, coverage, tier, kind) become plain text; Chip is only for removable or toggleable things.
- 2026-11-22 · The gold `.glint-new` shimmer is replaced by a 1.5s purple left bar on rows that entered because of the user's edit (static under reduced motion).
- 2026-11-22 · Company opened without a screen: no screen check, and the screen-metrics block becomes a fixed "Key metrics" set.
- 2026-11-22 · `no-raw-style.test.ts` will enforce tokens-only styling (no hex, rgb, arbitrary sizes, uppercase, tracking, or mono outside the allow-list), alongside `no-stray-formatting.test.ts`.

## Phase 3: interaction architecture

- 2026-11-22 · Measured, not guessed: server `run_screen` on the real build takes 37–233 ms median (p90 up to 566 ms) per preset before HTTP, so live dragging can't round-trip. A client columnar evaluation of the same 7,992 × 70 data takes 3.1 ms median / 4.9 ms p95 at 4× CPU throttle. Details in `docs/interaction-architecture.md`.
- 2026-11-22 · Proposed (awaiting the user's OK): a client-side live preview with the server authoritative on settle, plus a CI parity test against the engine.
- 2026-11-22 · Float64 columns (1.84 MB gzip), not Float32 (1.01 MB): Float32's 6×10⁻⁸ error can flip threshold comparisons relative to the engine.
- 2026-11-22 · No Web Worker yet: compute uses under 10% of the budget. Revisit if the Phase 4 perf test's p95 exceeds 35 ms.
- 2026-11-22 · URL state stays hand-rolled (extend `useScreenUrlState` with `t`, `d`, `c`); selection changes replace history, screen edits push.
- 2026-11-22 · Histograms are binned client-side per universe (p1–p99, explicit underflow/overflow, missing vs n/m), so `/api/distribution` needs no contract change.

## Phase 4

- 2026-11-22 · 4.1 · The user approved a client-side live preview (server authoritative on settle) and the two contract changes (`/api/snapshot`, `FlagOut.severity`). Contract work goes on its own branch with `CONTRACT:` commits; nothing is pushed or opened as a PR without asking.
- 2026-11-22 · 4.1 · All three `@fontsource` packages exist (`atkinson-hyperlegible-next`, `ibm-plex-sans`, `ibm-plex-mono` 5.3.0), so no fallback was needed. `geist` is removed.
- 2026-11-22 · 4.1 · Old tokens were renamed mechanically (`surface-2`→`dune`, `surface`→`paper`, `bg`→`sand`, `text`→`ink-soft`, `accent`/`accent-2`→`forest`, `warn`→`caution`), then by hand where the role differs: focus is purple; pass/fail checks are forest/neg, not pos/neg (blue means "up").
- 2026-11-22 · 4.1 · `Badge` is removed. Flag counts and coverage are plain numbers, the company facts are a plain sentence, and `Chip` remains only for removable, toggleable or locked things (universe rules always applied by Glint show a lock).
- 2026-11-22 · 4.1 · The ◆ wordmark and the "◆ final" sieve marker are dropped; the wordmark is "Glint" in Atkinson 600 on the forest band.
- 2026-11-22 · 4.1 · Middle-dot strings left inside filter captions, sieve trays and near-miss rows are cleared when those components are rebuilt (items 3, 4, 7), not patched now.
- 2026-11-22 · 4.2 · The selected ticker and open drawer now live in the URL (`?t=`, `?d=1`), written with `replaceState(null, …)`: Next.js only syncs `useSearchParams` for history entries it didn't write, so passing `history.state` silently broke the sync.
- 2026-11-22 · 4.2 · The palette reaches the screener through a small window event channel (`lib/commands.ts`). Off the screener it navigates instead: companies open their page, presets go through `/?preset=<id>` (loaded once, then dropped from the URL), filters start a new screen.
- 2026-11-22 · 4.2 · `/` now opens the palette (it used to open the metric picker); `f` still adds a filter. ⌘K/Ctrl+K works even while typing. `o` on a row opens the full company page.
- 2026-11-22 · 4.2 · Density and the keyboard map moved into a Settings menu on the band; the separate Shortcuts button is gone.
- 2026-11-22 · 4.2 · Overlays (palette, shortcuts) render through a portal on `<body>`: the sticky header is its own stacking context, so the table's sticky header was drawing over them. Base CSS rules moved into `@layer base`, so utilities can override focus styling where a dialog already shows focus.
- 2026-11-22 · 4.3 · Contracts landed on their own branches and were merged in: `contract-flag-severity` (`FlagOut.severity`) and `contract-snapshot` (`/api/snapshot/meta`, `/api/snapshot/values`, plus `SnapshotMeta.screen_config`). Merging them also brought local `main` up to #59.
- 2026-11-22 · 4.3 · One screen engine in the browser (`lib/screen/engine.ts`, typed arrays, cached leaves and stats) serves both the live preview and mock mode; the row-based mock evaluator is deleted. It's held to the Python engine by `engine.parity.test.ts` against `web/mocks/parity.json`, which `glint fixtures synthetic` writes by running `run_screen` on a build of exactly the mock's 300 companies (12 presets + 3 edge-case screens: OR, between, missing-pass, sector percentile, vs-median, universe rules, sort, rank sum). 45/45 match on funnel, result order, ranks, scores and near misses.
- 2026-11-22 · 4.3 · The live preview shows from the first keystroke; once the server's answer for the same screen is current, it's shown instead (with its note messages). A disagreement is logged to the console. With the API down, the preview stays visible but dimmed, and the banner says it's an unconfirmed preview (it used to say "Showing the last results", which would no longer be true).
- 2026-11-22 · 4.3 · Histograms are binned in the browser over the current universe (30 bins over p1–p99, explicit underflow/overflow, missing vs n/m) and drawn at equal widths. The handle snaps to bin edges and rounds to a typeable step (`roundForInput`: 0.1%, 0.1x, whole days, 3 significant $).
- 2026-11-22 · 4.3 · Filter rows are a fixed grid (expand, metric, operator, threshold, count, remove) so counts line up; the rail is 22rem wide. The operator button flips ≥/≤ (and >/<); other comparators are in the expanded row.
- 2026-11-22 · 4.3 · Drag latency, measured (production build, mock data, `make perf`): this machine median 17 ms / p95 19–20 ms; 4× CPU throttle median 24–32 ms / p95 44–56 ms. The 50 ms target holds for the median everywhere and for p95 unthrottled; at 4× the p95 sits at the line. The perf test asserts what holds and prints the 4× p95. To get there: the sieve and rail render urgently from a funnel-only evaluation; the table and near misses render from `useDeferredValue` copies and are memoised with stable handlers; the toolbar, drawer, rows and histogram are memoised.
- 2026-11-22 · craft rules · The user's ten craft rules are now in the Visual standard ("Craft rules") and in DESIGN.md, applied where they have a target and guarded by tests where a test can catch them.
- 2026-11-22 · craft rules · Tokens are declared in OKLCH. The user's anchors round-trip exactly (`tokens.test.ts`). `pos`, `neg` and `caution` were at L 43.0 / 47.0 / 43.7%; they now share L 45%, and all stay ≥ 4.86:1 on dune. Tailwind's CSS build (Lightning CSS) serves the values as Lab, which renders the same; the stylesheet is the source of truth.
- 2026-11-22 · craft rules · Borders are ink with alpha: `line` 12%, `line-strong` 62% (4.0 / 4.4 / 3.8:1 on sand / paper / dune).
- 2026-11-22 · craft rules · Icon stroke is proportional to the text: drawn on a 16-unit grid at 1em, with stroke 1.35 / 1.6 / 1.85 units for weights 400 / 500 / 600 (the fonts' stem ≈ 0.085 / 0.1 / 0.115 em). This replaces the plan's fixed-pixel idea, because it matches at every text size. Every text glyph and emoji icon was replaced; ⚑ became the word "Flags", and the ◆ final-stage marker is gone.
- 2026-11-22 · craft rules · Edge fades use the user's 15% / 85% stops, each capped at 4rem so wide rows like the sieve keep their ends. They apply only to clipped sides. The results table fades only its trailing edge, because the ticker column is sticky.
- 2026-11-22 · craft rules · Popovers (Menu, column picker) became sheets (8px radius, 8px padding), so their rows' inner radius is 8 − 8 = 0. Plain `rounded` / `rounded-sm…xl` are banned in favour of the radius tokens.
- 2026-11-22 · craft rules · Dark mode stays out (the user's call); its rule (depth from lighter surfaces) is recorded. Multiply-blend has no target yet (no images).
- 2026-11-22 · craft rules · Drag latency re-measured after the icon set (production, `make perf`): 4× CPU throttle median 18 ms / p95 26 ms (was 24–32 / 44–56), this machine 17 / 19 ms. Replacing text glyphs with SVG icons removed per-render text shaping. The 50 ms target now holds at p95 under 4× too, and the perf test asserts it.

- 2026-11-23 · 4.4 · Sieve stages scale every bar to the universe (linear, not √): kept forest, failed a quiet line tone, no data hatched. "removes the most" is the label, and it adds "N have no ROIC" when missing data is most of what that stage removed. Exact counts are in a hover/focus tooltip; counts tick (200ms) and get a 1.5s purple underline when an edit changes them; the trays fill once on first load (the one orchestrated moment).
- 2026-11-23 · 4.4 · Selecting a stage opens the companies it removed (`ScreenEngine.removedAt`, live), closest first. Each has its value, its gap, and "Include", which moves the threshold just far enough (`relaxCondition`, rounded to a typeable step) and shows the resulting count, or "no change in results" when the company fails a later filter anyway. Missing-data removals get one summary line with "Let missing values pass", because no threshold can bring them back. "Edit this filter" jumps to the row. Include is offered for top-level conditions only; OR groups get "Edit this filter".
- 2026-11-23 · 4.4 · Gaps that round to zero read "< 0.1 pp" / "< 0.1x", never "0.0 pp off".
- 2026-11-23 · 4.4 · Perf with ticking counts, measured under heavy machine load (load average ≈ 16): this machine 16 / 21 ms (median / p95); 4× throttle 22–25 / 33–37 ms. Within target.
- 2026-11-23 · 4.5 · No 100-row cap: the table renders every passing company from the live engine (virtualised); the server's response stays authoritative for the funnel, near misses and note messages, and the console check now requires the server's capped rows to be the first rows of the live list. CSV export asks for up to the API's 1,000-row maximum and says how many it wrote ("the first 1,000 of N" when larger).
- 2026-11-23 · 4.5 · On ranked screens the Score column always sits right after the name (a preset's `rank_score` column is moved there). Adding a filter adds its metric as a column, so the table shows what the screen tests.
- 2026-11-23 · 4.5 · Table names are display-normalised (`lib/names.ts`): title case for all-caps names (short vowel-less or ≤3-letter words kept as acronyms), legal suffixes and EDGAR state tags dropped. The full legal name is the cell's tooltip and stays in the drawer and company page.
- 2026-11-23 · 4.5 · Screened and score columns (and market cap) are crisp; the rest are soft. Info marks sit in a fixed slot left of the number, so decimals align. Numeric headers explain — vs n/m. The sticky ticker column casts an edge shadow once the table scrolls sideways. Hovering a row draws a sector-percentile tick under each screened value. The selected row is dune with a purple bar; row hover uses an opaque `row-hover` token so the sticky cell matches its row.
- 2026-11-23 · 4.5 · `x` pins a row for comparison, kept in `?c=` (at most three; pinning a fourth drops the oldest); the compare tray is 4.9.
- 2026-11-23 · 4.5 · Deferred: Shift-click secondary sort. The screen DSL's `sort` takes a single field, so it needs a contract change (and the engine) before the UI can offer it.
