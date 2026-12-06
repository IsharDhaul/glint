# Glint design

> **6 Dec 2026:** `docs/design/HANDOFF.md` is now the design source of truth (WT-40 to WT-51). Where this page disagrees with it, HANDOFF.md wins; WT-40 rewrites this page to match.

This page is the short reference for anyone touching the UI. The direction is in `docs/design-direction.md`, and the reference for the shell and the fund-era screens is `explore/mockups/app.html` (PLAN.md §4.9). The v0.1 **Visual standard** (`docs/glint-ui-upgrade.md`) and the component handoff (`docs/ui-spec.md`) still bind where this page doesn't override them.

The tokens live in `web/src/app/tokens.css` (imported by `globals.css`), with their names in `web/src/lib/tokens.ts`. The living reference is `/dev/kitchen-sink`, which draws the kit and the charts in both themes side by side. Every token value's source, and every nudge made for contrast, is in `docs/decisions/WT-23.md`.

Components use token classes only (`bg-paper`, `text-ink-soft`, `text-label`, `rounded-panel`, …), never a raw colour, size, `uppercase` or `tracking-*`. `web/src/lib/no-raw-style.test.ts` enforces this, alongside `no-stray-formatting.test.ts` for numbers.

## Concept: the assay

A universe of companies falls through the sieve. Each filter keeps some, rejects some, and sets aside the ones it couldn't test because the data isn't there. The sieve is the one memorable element; everything around it stays quiet.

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
| `ground` | `#0E1A13` | `#E8DCC4` | Page ground |
| `paper` | `#14231A` | `#F6F1E7` | Everything that is read: tables, drawer, panels, inputs, popovers |
| `dune` | `#1B2D22` | `#DDCFB2` | Table header, hover (via `row-hover`), pressed, the current rail entry |
| `band` | `#0A140E` | `#1F3D2B` | The top band |
| `band-ink` / `band-soft` | `#EFE6D2` / `#8F937F` | `#E8DCC4` / `#B6B49E` | Text on the band: active / inactive |
| `ink` | `#EFE6D2` · 14.4 / 13.2 / 11.7 | `#16261C` · 11.6 / 14.0 / 10.2 | **Crisp:** ticker-adjacent facts, the screen's metric values, counts |
| `ink-soft` | `#C9BFA8` · 9.8 / 9.0 / 8.0 | `#334238` · 7.8 / 9.4 / 6.9 | **Soft:** labels, prose, 10-K facts |
| `muted` | `#8F937F` · 5.6 / 5.2 / 4.6 | `#4F5345` · 5.8 / 7.0 / 5.1 | **Quiet:** meta, units, sources, `—` and `n/m` |
| `brand` / `on-brand` | `#D9CBAA` / paper · 11.1 / 10.2 / 9.0 | `#1F3D2B` / paper · 8.8 / 10.6 / 7.7 | Tickers, "kept", primary buttons, passed checks |
| `hand` | `#A78BFA` · 6.6 / 6.0 / 5.3 | `#8B5CF6` · 3.1 / 3.8 / 2.7 | **The user's hand only:** focus ring, selection, threshold handle, the current rail and tab marker, a count an edit changed. Never data. |
| `hand-ink` | `#C4B5FD` · 9.7 / 8.9 / 7.9 | `#5B2ED1` · 5.6 / 6.8 / 4.9 | Purple as text (the palette's active row) |
| `pos` / `neg` | `#7CAFE8` / `#EB8F74` | `#1D5695` / `#952A10` | Up (blue) / down (vermilion), always with a sign and an arrow. `neg` also marks failures and errors. |
| `caution` / `caution-wash` | `#D6A13C` / `#2A2615` | `#774A07` / `#F1E2C2` | Stale, flags, warnings; the Illustrative label |
| `nodata` | `#7F7B68` · 4.2 / 3.8 / 3.4 | `#7D735C` · 3.5 / 4.2 / 3.0 | No-data bars, always hatched (`.hatch`, or the visx `Hatch`) |
| `line` / `line-strong` | ink at 10% / 40% | ink at 12% / 62% | Dividers / control borders (≥ 3:1) |
| `chart-a` / `chart-b` / `chart-c` | brand / `#6F8B78` / pos | brand / `#7D6D48` / pos | Chart series: the subject, a peer, the benchmark |
| `banner` / `on-banner` | `#D9A440` / `#16261C` | same | Synthetic-data banner and the Fictional label (`.banner-hatch`), the only ochre fill |
| `scrim` | dark, 60% | ink, 30% | Behind modal sheets and the palette |

Colour rules:
- **Brand never means "up".** Blue does.
- **Purple never encodes data.**
- **Up, down and caution share one lightness** in each theme (74% Night, 45% Assay), so none reads heavier.
- **Missing data is hatched, never colour alone.**
- **Panels are separated by surface** (paper on ground), not by shadows.

Other pairs: band-ink on band 15.1 (Night) / 8.8 (Assay); band-soft on band 5.9 / 5.7; on-banner on banner 7.0; caution on caution-wash 6.5 / 5.9.

## Type

| Family | Token | Carries |
|---|---|---|
| Atkinson Hyperlegible Next | `font-words` (the body default) | Prose, labels, navigation, 10-K facts, names |
| IBM Plex Sans | `.num`, `table`, `time`, decimal inputs; `Num`, `DateText`, `Ticker` | Every number and date, with tabular figures; tickers at 600. Atkinson's slashed zero makes a date look like code. |
| IBM Plex Mono | `font-code`; `Id` | Accessions, build ids, XBRL tags, formulas. Nothing else. |

All three are self-hosted through `@fontsource`. No weight goes below 400.

| Class | Size / line height | Use |
|---|---|---|
| `text-title` | 24/32 | Page title |
| `text-section` | 16/24 | Section and panel titles, sentence case |
| `text-prose` | 15/24 | Prose; wrap in `max-w-prose` |
| `text-label` | 13/20 | Labels, navigation, buttons |
| `text-cell` | 13/20 | Table cells |
| `text-head` / `text-meta` | 12/16 | Table headers / meta |
| `text-figure` | 20/28 | Price, market cap, sieve counts, KPI values |

## The shell

- **Band** (48 px): wordmark, "Paper only · no real money" (lg and up), ⌘K search, the theme switch, Settings, the shortcut sheet; below xl, a Menu with every nav entry.
- **As-of line**: under the band on every page at every width (SPEC §2.11), dates as `<time>`.
- **Rail** (xl and up, 208 px): Dashboard, Screener, Research, Calls, Pitches, Fund, Agent room; then Library (Saved, Presets, Metrics, About); Settings at the foot. The current entry has a dune fill and a purple marker. Entries come from one list, `components/layout/nav.ts`, which also lists the stub routes.
- **Stub pages** (`StubPage`): every registered route that isn't built says which worktree builds it and offers "Run a screen in the meantime". They have no illustrative numbers.

## Shape, elevation, motion

- **Radius by hierarchy:** `rounded-control` (2px), `rounded-panel` (4px), `rounded-sheet` (8px). Fully round only for removable or toggleable chips and the paper-only tag.
- **Elevation:** `shadow-overlay`, used only by the drawer, popovers, dialogs and a panel being dragged.
- **Focus:** `--focus-ring` gives a 2px paper gap, then 2px of the hand, on `:focus-visible`.
- **Motion only answers a change** (PLAN.md §4.9):
  - a count ticks when an edit or a new close changes it (`CountTick`, 200 ms, then a short purple underline);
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

## Density

Density is `data-density="compact" | "comfortable"` on `<html>`, persisted in localStorage and applied before first paint by `PREFS_SCRIPT`.

| Token (class) | Compact | Comfortable |
|---|---|---|
| `--row-h` (`h-row`) | 32px | 40px |
| `--ctl-h` (`h-ctl`) | 28px | 36px |
| `--cell-x` (`px-cell`) | 8px | 12px |
| `--panel-pad` (`p-panel`) | 12px | 16px |

## Components (`web/src/components/ui`)

| Component | Notes |
|---|---|
| `Button`, `IconButton` | Primary (brand), secondary (paper + `line-strong` border), ghost. `IconButton` requires a label. |
| `Chip` | Only for removable, toggleable or locked things. Anything static is plain text. |
| `Panel`, `KpiStrip` | Paper on ground; a header with title, a provenance label or note, actions and a drag-handle slot. The panel is a region named by its title. |
| `Table`, `Th`, `Td`, `Tr` | New tables: Plex tabular figures, muted sentence-case headers on dune, numbers right-aligned (`num`), `crisp` for the screen's own values. |
| `Tabs` | WAI-ARIA tabs, controlled (so the tab can live in the URL); ←/→/Home/End; the purple underline marks the selected tab. |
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
