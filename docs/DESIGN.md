# Glint design

This page is the short reference for anyone touching the UI. The direction is in `docs/design-direction.md`, and the reference for the shell and the fund-era screens is `explore/mockups/app.html` (PLAN.md §4.9). The v0.1 **Visual standard** (`docs/glint-ui-upgrade.md`) and the component handoff (`docs/ui-spec.md`) still bind where this page doesn't override them.

The tokens live in one shared file, `web/src/app/tokens.css`: colour for both themes, type, spacing, widths, rules, radius and motion. `globals.css` imports it and holds the base rules. The token names are in `web/src/lib/tokens.ts`. The living reference is `/dev/kitchen-sink`, which draws the kit and the charts in both themes side by side. The theme is Hallmark's **Almanac**, dealt for a dense, figure-led tool; why it was chosen and what each value replaced is in `docs/ui-audit-before.md` and `docs/decisions/ui-upgrade.md`. The earlier forest, sand and purple values are recorded in `docs/decisions/WT-23.md`.

Components use token classes only (`bg-paper`, `text-ink-soft`, `text-label`, `rounded-panel`, …), never a raw colour, size, `uppercase` or `tracking-*`. `web/src/lib/no-raw-style.test.ts` enforces this, alongside `no-stray-formatting.test.ts` for numbers.

## Concept: the assay, printed as an almanac

A universe of companies falls through the sieve. Each filter keeps some, rejects some, and sets aside the ones it couldn't test because the data isn't there. The sieve is the one memorable element; everything around it stays quiet.

The register is a reference book's: a pale printed sheet on slate stock, blue-black ink, figures in mono lined up to the decimal, rules in two weights, square corners, and one deep magenta kept for the user's own hand. The rules and the numerals carry the authority, not colour or ornament.

## Themes

**Night** (dark) is the default; **Assay** (light) is the other (PLAN.md D11, `Theme` in `contracts/enums.py`). Both come from one set of roles in OKLCH.

- `<html data-theme="night">` is the server default. `PREFS_SCRIPT` applies the stored choice (`glint.theme` in localStorage) before first paint.
- Switch it with the Night / Assay control on the band (md and up) or in the Settings menu (everywhere).
- Any element with `data-theme` re-themes its subtree. A portalled popover copies its trigger's theme.
- Code that can't use a class (canvas charts) resolves a token with `resolveColor` / `useTokenColors` (`lib/tokens.dom.ts`), which repaint when the theme changes.

## Colour

Every text token meets **4.5:1** on `ground`, `paper` and `dune` in both themes; `tokens.test.ts` checks every rule below. Ratios are against ground / paper / dune.

| Token | Night | Assay | Use |
|---|---|---|---|
| `ground` | `#0A1016` | `#C4CBD2` | Page ground: slate stock (Assay), blue-black (Night) |
| `paper` | `#10181F` | `#E5EAEF` | The printed sheet: everything that is read (tables, drawer, panels, inputs, popovers) |
| `dune` | `#1A232B` | `#B4BCC2` | Hover (via `row-hover`), pressed, the current rail entry, a well |
| `band` | `#050A0F` | `#0E171F` | The top band, the ink band in both themes |
| `band-ink` / `band-soft` | `#E5EAEF` / `#9EA6AD` | `#E5EAEF` / `#AAB2BA` | Text on the band: active / inactive |
| `ink` | `#E5EAEF` · 15.8 / 14.8 / 13.2 | `#060E15` · 11.9 / 16.0 / 10.0 | **Crisp:** heads, ticker-adjacent facts, the screen's metric values, counts |
| `ink-soft` | `#C4CBD2` · 11.7 / 11.0 / 9.8 | `#1F282F` · 9.2 / 12.4 / 7.8 | **Soft:** labels, prose, 10-K facts |
| `muted` | `#97A0A7` · 7.2 / 6.7 / 6.0 | `#3B434B` · 6.1 / 8.3 / 5.2 | **Quiet:** meta, units, sources, `—` and `n/m` |
| `brand` / `on-brand` | `#BFD4E7` / paper · 12.5 / 11.7 / 10.5 | `#132539` / paper · 9.5 / 12.8 / 8.0 | The ink's own blue: tickers, "kept", primary buttons, passed checks |
| `hand` | `#DB5FA1` · 5.6 / 5.3 / 4.7 | `#9D0367` · 4.9 / 6.6 / 4.1 | **The user's hand only**, Almanac's one magenta: focus ring, selection, threshold handle, the current rail and tab marker, a count an edit changed. Never data. |
| `hand-ink` | `#F197C2` · 9.0 / 8.5 / 7.6 | `#830054` · 6.2 / 8.3 / 5.2 | Magenta as text (the palette's active row) |
| `pos` / `neg` | `#7CB3EB` / `#EF9179` | `#004985` / `#861600` | Up (blue) / down (red), always with a sign and an arrow. `neg` also marks failures and errors. |
| `caution` / `caution-wash` | `#D6A54D` / `#2E2511` | `#624000` / `#EEE0C4` | Stale, flags, warnings; the Illustrative label |
| `nodata` | `#717C86` · 4.5 / 4.2 / 3.7 | `#555F68` · 4.0 / 5.4 / 3.4 | No-data bars, always hatched (`.hatch`, or the visx `Hatch`) |
| `line` / `line-strong` | ink at 10% / 40% | ink at 14% / 60% | Hairlines between rows / control borders (≥ 3:1) |
| `rule` | `#7E878F` · 5.3 / 4.9 / 4.4 | `#2B343B` · 7.8 / 10.5 / 6.6 | Almanac's firm rule: 2px under a page or section head and a table head (≥ 3:1) |
| `chart-a` / `chart-b` / `chart-c` | brand / `#678E97` / pos | brand / `#406B75` / pos | Chart series: the subject, a peer, the benchmark |
| `banner` / `on-banner` | `#D9A440` / `#060E15` | same | Synthetic-data banner and the Fictional label (`.banner-hatch`), the only ochre fill |
| `scrim` | dark, 60% | ink, 35% | Behind modal sheets and the palette |

Colour rules:
- **Brand never means "up".** Blue data does; brand is the ink's own blue-black (Assay) or pale blue (Night), used for identity, never for direction.
- **Magenta never encodes data.** It is the user's hand, and it stays under 5% of a screen.
- **Up, down and caution share one lightness** in each theme (75% Night, 40% Assay), so none reads heavier.
- **Missing data is hatched, never colour alone.**
- **No boxed cards, no shadows on surfaces.** A surface is set apart by a paper step and a rule; only floating overlays carry `shadow-overlay`.

Other pairs: band-ink on band 16.5 (Night) / 15.0 (Assay); band-soft on band 8.0 / 8.4; on-banner on banner 8.6; caution on caution-wash 6.7 / 7.2.

## Type

| Family | Token | Carries |
|---|---|---|
| IBM Plex Sans | `font-words` (the body default) | Heads (600), prose, labels, navigation, 10-K facts, names |
| IBM Plex Mono | `.num`, `time`, decimal inputs; `Num`, `DateText`, `Ticker`, `Id` (`font-code`) | Every figure, ticker and date, tabular and right-aligned in columns; accessions, build ids, XBRL tags and formulas. Never labels or words. |

Almanac names Hanken Grotesk and Newsreader. Glint self-hosts only Plex, so Plex Sans stands in for both, and Plex Mono is Almanac's own figure face. Both are self-hosted through `@fontsource`, and no weight goes below 400. Every `table` sets tabular figures in whatever face a cell uses.

| Class | Size / line height | Use |
|---|---|---|
| `text-display` | 32/38 | The home page's head only |
| `text-title` | 24/30 | Page title, over a firm rule |
| `text-section` | 18/24 | Section and panel titles, sentence case |
| `text-prose` | 16/26 | Prose; wrap in `max-w-measure` (36rem, about 70 characters) |
| `text-label` | 13/20 | Labels, navigation, buttons |
| `text-cell` | 13/20 | Table cells |
| `text-head` / `text-meta` | 12/16 | Table headers / meta |
| `text-figure` | 20/28 | Price, market cap, sieve counts, KPI values |

## Spacing and widths

Tailwind's 4px step is the spacing scale (`p-1` is 4px, `p-4` 16px, `p-10` 40px), declared in `tokens.css`. Named jobs sit on top of it:
- `px-gutter`: a page's side gutter, 24px.
- `gap-section`: the gap between a page's sections, 40px.
- the density tokens: `h-row`, `h-ctl`, `px-cell`, `p-panel`.

Widths are `max-w-measure` (36rem) for prose and `max-w-page` (80rem) for a page's content.

## The shell

- **Band** (48 px): wordmark, "Paper only · no real money" (lg and up), ⌘K search, the theme switch, Settings, the shortcut sheet; below xl, a Menu with every nav entry.
- **As-of line**: under the band on every page at every width (SPEC §2.11), dates as `<time>`.
- **Rail** (xl and up, 208 px): Dashboard, Screener, Research, Calls, Pitches, Fund, Agent room; then Library (Saved, Presets, Metrics, About); Settings at the foot. The current entry has a dune fill and a purple marker. Entries come from one list, `components/layout/nav.ts`, which also lists the stub routes.
- **Stub pages** (`StubPage`): every registered route that isn't built says which worktree builds it and offers "Run a screen in the meantime". They have no illustrative numbers.

## Shape, elevation, motion

- **Square surfaces (Almanac):**
  - `rounded-control` is 2px;
  - `rounded-panel` and `rounded-sheet` are 0;
  - fully round only for removable or toggleable chips.
- **Two rule weights:**
  - `border-line` (1px hairline) parts rows and divisions;
  - `border-b-2 border-rule` draws one firm line under a page head, a section head or a table head.
  - Nothing heavier.
- **Elevation:** `shadow-overlay`, used only by the drawer, popovers, dialogs and a panel being dragged. Surfaces never carry a shadow.
- **Focus:** `--focus-ring` gives a 2px paper gap, then 2px of the hand, on `:focus-visible`.
- **Motion only answers a change** (PLAN.md §4.9):
  - a count ticks when an edit or a new close changes it (`CountTick`, 200 ms, then a short magenta underline);
  - a panel or popover slides in when you open it (`panel-in`, 120 ms);
  - a fill gets one stamp (`stamp`, for WT-34);
  - a row an edit brought in gets `.entered`.
  - Nothing moves on its own, and there's no fake live ticking.
  - `prefers-reduced-motion` turns every CSS animation and transition off globally. `useReducedMotion()` covers JS-driven motion.

## Craft rules

These are binding; the full wording is in the Visual standard.
- **Nested corners:** inner radius = outer − padding (`rounded-in-sheet`; `.in-sheet` does it for panels inside the drawer).
- **Borders:** `line` and `line-strong` are ink with alpha, never solid hexes, in both themes.
- **Colour:** tokens are OKLCH. Gradients interpolate `in oklch`.
- **Icons:** only `Icon` / `IconSwap`, 1em, stroke matched to the text weight (`weight={400|500|600}`). `grip` is the drag handle.
- **Horizontal scrollers:** `FadeScroller` or `useScrollEdges` + `.fade-x` (`.fade-x-end` for tables with a sticky first column).
- **Viewport units:** `dvh` only.
- **Night gets depth from lighter surfaces**: ground, then paper, then dune, each a step lighter. Shadows only lift overlays.
- **Figures:** Plex Mono, right-aligned in a column. Mono sets numerals and identifiers, never a label or a sentence's words.

## Density

Density is `data-density="compact" | "comfortable"` on `<html>`, persisted in localStorage and applied before first paint by `PREFS_SCRIPT`.

| Token (class) | Compact | Comfortable |
|---|---|---|
| `--row-h` (`h-row`) | 32px | 40px |
| `--ctl-h` (`h-ctl`) | 32px | 36px |
| `--cell-x` (`px-cell`) | 8px | 12px |
| `--panel-pad` (`p-panel`) | 12px | 16px |

## Components (`web/src/components/ui`)

| Component | Notes |
|---|---|
| `Button`, `IconButton` | Primary (brand), secondary (paper + `line-strong` border), ghost. `IconButton` requires a label. |
| `Chip` | Only for removable, toggleable or locked things. Anything static is plain text. |
| `Panel`, `KpiStrip` | Paper on ground; a header with title, a provenance label or note, actions and a drag-handle slot. The panel is a region named by its title. |
| `Table`, `Th`, `Td`, `Tr` | New tables: Plex tabular figures, muted sentence-case headers on dune, numbers right-aligned (`num`), `crisp` for the screen's own values. |
| `Tabs` | WAI-ARIA tabs, controlled (so the tab can live in the URL); ←/→/Home/End; the magenta underline marks the selected tab. |
| `Popover` | **One at a time**, through a shared store; Floating UI flips and shifts it to stay on screen. `mode="hover"` opens on hover (after 300 ms) and on focus, role tooltip, read-only: no controls, no alerts. `mode="click"` is a named dialog (`label`): focus moves in, Esc returns it to the trigger. `closePopovers()` clears it. |
| `TickerPreview` | A ticker link with a hover/focus preview: display name, sector, price and market cap with their dates. A missing value shows its glyph and reason inline; a failed fetch says so in words. The company is fetched when the preview opens. |
| `Skeleton`, `TableSkeleton` | Shaped like what's coming; the loading container carries `role="status"`, `aria-busy` and a name. |
| `EmptyState`, `ErrorState` | Empty says what isn't here and offers the next action; error names the source that failed ("Prices didn't load.") and retries only that. |
| `Provenance` | **Real** (brand dot), **Illustrative** (caution on the wash), **Fictional** (the banner's hatched ochre). On every panel whose content isn't plainly from the build. |
| `CountTick` | A count that ticks to its new value; screen readers get the final value. |
| `Num`, `DateText`, `Id`, `Ticker` | The type families as components. |
| `Tooltip`, `InfoTip` | v0.1's CSS tooltips, kept on today's pages; new work uses `Popover`. |
| `NullValue`, `InfoMark` | `—` missing, `n/m` not meaningful, ⓘ for info notes, each with a plain-language reason. |
| `SieveBar`, `Histogram`, `PercentileTick` | v0.1's div-based versions on the screener; the visx versions below replace them in WT-27. |
| `Drawer` | Right side, `role="dialog"`, 8px leading corners, `shadow-overlay`. Esc and the backdrop close it; focus is trapped, then returned. |

## Charts (`web/src/components/charts`)

| Component | Notes |
|---|---|
| `PriceChart` | Lightweight Charts (D12) with **TradingView's attribution logo on**. `series[0]` is the subject (area), others are dashed comparisons; `percent` draws % change; `markers` are filing pins. It draws only the closes it's given, with a text summary computed from them. |
| `Sieve` | One tray per stage against the universe: kept (brand), failed (dune), no data (hatched). Each stage is a list item with its counts in words. |
| `Histogram` | Kept bins in brand, removed in `line-strong`, the threshold in the hand; a split bin is drawn in two. |
| `PercentileTick` | A track, the median tick, the company's dot, "p87". |
| `Meter` | Conviction from reject to approve, `role="meter"`, captioned **"The agents' opinion, not a forecast."** |
| `Sparkline` | Blue if the last value is at or above the first, vermilion if below; the label says which and by how much. |
| `DragGrid` | dnd-kit grid of panels. Only the grip handle drags; Space, arrows and Space work from the keyboard, with announcements. Reports the order through `onReorder` (WT-34 saves it per owner). |

## Web dependencies (added by WT-23 for the later web worktrees)

`lightweight-charts`, `@visx/{scale,shape,group,pattern,responsive,axis,event,curve}`, `@dnd-kit/{core,sortable,utilities}`, `@floating-ui/react`. Only one web worktree at a time may change `web/package.json` (PLAN.md §4.9); each addition and its reason are in `docs/decisions/WT-23.md`. Recharts stays until nothing uses it (D12).

## Accessibility

- Text meets 4.5:1 and controls, focus and no-data bars meet 3:1, in both themes (`tokens.test.ts`).
- axe runs on every page, stubs included, in both themes at 1440 and 390 wide (`e2e/a11y.spec.ts`).
- Table headers have `scope`; sortable headers use `aria-sort`.
- No information depends on colour alone. Changes carry a sign and an arrow, nulls have glyphs, pass/fail carries ✓/✗ and words, and every chart has a text alternative built from its numbers.
