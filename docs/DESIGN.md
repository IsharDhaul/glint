# Glint design

> **10 Dec 2026:** this page follows Dune (`docs/design/DUNE.md`, decided 8 Dec 2026, built in WT-57 to WT-62). Where they disagree, DUNE.md and its artboards win, and `docs/design/MOTION.md` wins on motion. The token tables below are read from `web/src/app/tokens.css` and `web/src/lib/motion/tokens.ts` as of `607fa32`. The component and chart tables further down are WT-23's and have not been revised for Dune yet.

This page is the short reference for anyone touching the UI. The direction is `docs/design/DUNE.md`; the reasons behind each token value are in `docs/decisions/WT-57.md` (colour, type, the paper theme) and `docs/decisions/WT-58.md` (the sky and motion).

The tokens live in `web/src/app/tokens.css` (imported by `globals.css`), with their names in `web/src/lib/tokens.ts`. Motion tokens live in `web/src/lib/motion/tokens.ts`. The living reference is `/dev/kitchen-sink`; the sky has its own at `/dev/sky`.

Components use token classes only (`bg-paper`, `text-ink-soft`, `text-label`, `rounded-panel`, …), never a raw colour, size, `uppercase` or `tracking-*`. `web/src/lib/no-raw-style.test.ts` enforces this, alongside `no-stray-formatting.test.ts` for numbers.

## Concept: Dune

An espresso ground under a night sky, sand ink, one copper accent (DUNE.md D1, D2). The sky is real telescope photography graded to the palette and kept quiet behind the content (D3); motion is calm (D4). Figures always sit on a card, a well or a shade, never straight on the sky (WT-58).

## Themes

- **Night** is the theme. It carries Dune, and it is the only one the UI offers: there is no theme switch in the product.
- **Assay** (light) is parked (HANDOFF.md §2). Its block still defines every token and passes every contrast rule, and a stored `glint.theme` still applies before first paint through `PREFS_SCRIPT`, but nothing designs for it.
- **Paper** is the pitch slide's palette, not a theme anyone picks: only slides set `data-theme="paper"` (`PitchCanvas`), so the web slide and the PowerPoint deck share the same four colours (WT-57).
- Any element with `data-theme` re-themes its subtree. A portalled popover copies its trigger's theme.
- Code that can't use a class (canvas charts) resolves a token with `resolveColor` / `useTokenColors` (`lib/tokens.dom.ts`), which repaint when the theme changes.

## Colour

Every text token meets **4.5:1** on `ground`, `paper` and `dune`, and on `well` and `raised` as well; controls, focus and no-data marks meet **3:1**. `tokens.test.ts` checks every rule below for Night, Assay and Paper. Ratios are Night's, against ground / paper / dune.

Surfaces rise toward the reader: **well, ground, paper, dune, raised**.

| Token | Night | Use |
|---|---|---|
| `well` | `#0A0806` | Inset: tables, code, chart beds |
| `ground` | `#110E0B` | Page ground |
| `paper` | `#1B1611` | Cards. Over the sky it is drawn at 86% (`paper-sky`) |
| `dune` | `#201A14` | Between card and raised: hover fills (via `row-hover`), tracks |
| `raised` | `#251E17` | Lifted panels and menus. Over the sky, 90% (`raised-sky`) |
| `band` | `#0A0806` | The top bar: the well's tone, darker than the ground |
| `band-ink` / `band-soft` | `#EDE3CF` / `#978B79` · 15.7 / 6.0 on band | Text on the bar: active / inactive |
| `ink` | `#EDE3CF` · 15.1 / 14.1 / 13.5 | Titles and values |
| `ink-soft` | `#C4B8A2` · 9.8 / 9.2 / 8.8 | Body text |
| `muted` | `#978B79` · 5.8 / 5.4 / 5.1 | Captions, meta, units, sources, `—` and `n/m` |
| `brand` / `on-brand` | `#C98A52` / `#1B1611` · 6.6 / 6.2 / 5.9; on-brand on brand 6.2 | **Copper, the accent:** one primary action per view, and links |
| `brand-soft` | `#D8B48A` · 9.9 / 9.2 / 8.9 | Its hover and label tone; constellation lines |
| `hand` / `hand-ink` | `#F0C987` · 12.3 / 11.5 / 11.0 | **The highlight:** the focus ring and the one selected thing. Never data. |
| `pos` / `neg` (`up` / `down`) | `#7FB6EE` / `#E5605A` · 9.0 / 8.4 / 8.1 and 5.6 / 5.3 / 5.0 | Up is blue, down is red, always with a sign and an arrow. `neg` also marks failures and errors. |
| `caution` / `caution-wash` | `#D9B44A` / `#2A2312` · 9.7 / 9.0 / 8.7; 7.9 on the wash | Stale, flags, warnings; the Illustrative label. A yellow, kept clear of copper and of red |
| `nodata` | `#857A69` · 4.6 / 4.3 / 4.1 | No-data bars, always hatched (`.hatch`, or the visx `Hatch`) |
| `line` / `line-strong` | ink at 10% / 38% | Dividers / control borders. Strong is 38%, not DUNE.md's 34%, which gave 2.7:1 (WT-57) |
| `chart-a` / `chart-b` / `chart-c` | brand / `#A8987C` (sand) / pos | Chart series: the subject, a peer, the benchmark |
| `agent-analyst` / `agent-risk` / `agent-pm` | `#84C7D3` / `#EDAAA4` / `#B3CC8B` | The three agents' lanes, fund and agent room only, always with a role label |
| `banner` / `on-banner` | `#D9A440` / `#1B1611` · 8.0 | Synthetic-data banner and the Fictional label (`.banner-hatch`), the only ochre fill |
| `shade-soft` / `shade` / `shade-strong` | ground at 30% / 55% / 85% | Behind text laid over the sky |
| `scrim` | near-black at 60% | Behind modal sheets and the palette |

Colour rules:
- **Copper never means direction.** Up is blue, down is red, and the accent sits at least 25° of hue from both (`tokens.test.ts`, which replaced WT-40's shared-lightness rule).
- **The highlight never encodes data.** It marks focus and the one selected thing.
- **One primary action per view** carries the accent.
- **Missing data is hatched, never colour alone.**
- **Nothing sits straight on the sky.** A figure goes on a card, a well or a shade; a page's body stays veiled at 86% until the page opens it (`useSkyOpen`, `useSkyActs`; `e2e/sky.spec.ts`).

**Paper (the pitch slide):** sand `#EDE3CF` ground, ink `#1C1611`, bronze `#7A4E2A` as the accent and for accent text (5.6:1 on sand), and copper `#C98A52` as a fill only (2.3:1, so never text, and the latest bar also carries its printed value). The deck uses the same four colours (WT-57).

## Type

| Family | Token | Carries |
|---|---|---|
| Schibsted Grotesk 600 | `font-display` | Page titles, scene titles, headline figures. Tracking −0.035em |
| Atkinson Hyperlegible Next | `font-words` (the body default) | Prose, labels, navigation, captions, 10-K facts, names. Body text is never set in the display face (WT-57, WT-62) |
| IBM Plex Sans | `.num`, `table`, `time`, decimal inputs; `Num`, `DateText`, `Ticker` | Every number and date, with tabular figures; tickers at 600. A figure in the display face uses proportional figures |
| IBM Plex Mono | `font-code`; `Id` | Accessions, build ids, XBRL tags, formulas. Nothing else |
| Cormorant Garamond 700 | `font-wordmark` | The wordmark only |

All five are self-hosted through `@fontsource`. No weight goes below 400. Fraunces is gone.

Display sizes are container-relative (`cqw` against the page shell, an `@container`), so a narrow pane scales the type, not the window. A slide is its own container.

| Class | Size / line height | Use |
|---|---|---|
| `text-hero` | `clamp(60px, 9.6cqw, 140px)` / 0.95 | The home h1 |
| `text-stat` | `clamp(56px, 7.4cqw, 108px)` / 1 | A headline figure |
| `text-display` | `clamp(44px, 6.6cqw, 96px)` / 1 | A page h1 |
| `text-scene` | `clamp(44px, 5.2cqw, 74px)` / 1.02 | A scene title (home sections) |
| `text-headline` | 44/50 | A large heading inside a page |
| `text-figure-xl` / `text-figure` | 40/44 / 20/28 | Large and standard figures: price, market cap, KPI values |
| `text-wordmark` | 34/34 | The wordmark |
| `text-lead-home` | 23/34 | The home lead (WT-59) |
| `text-scene-body` | 20/31 | A home scene's body (WT-59) |
| `text-lead` | 19/28 | A page's lead, under its h1 |
| `text-report` | 18/30 | Research report prose |
| `text-title` | 24/32 | Titles below the display size: cards, panels, dialogs |
| `text-section` | 16/24 | Section titles, sentence case |
| `text-prose` | 15/22 | Body prose; wrap in `max-w-prose` |
| `text-label` / `text-cell` | 13/20 | Labels, navigation, buttons / table cells |
| `text-head` | 12/16 | Table headers |
| `text-meta` | 11/15 | Captions and meta (D10: smaller than before) |

## The shell

- **Top bar** (`TopBar`, 64 px, 72 px from md): the wordmark, the nav (Screener, Research, Pitches, Fund, Library; Calls only behind `NEXT_PUBLIC_GLINT_CALLS`, WT-61), Ask Nebula (Home), ⌘K search, and the Settings menu (rows, Reduce motion, shortcuts, All settings). It is see-through at the top of a page, so the header's sky starts under it. Entries come from one list, `components/layout/nav.ts`.
- **As-of line** (`AsOfLine`): under the bar on every page at every width (SPEC §2.11), dates as `<time>`.
- **The sky** (`components/sky/`, WT-58) is mounted once in the root layout. Pages declare their acts with `useSkyActs`, register their primary card with `useSkyFocus`, and wrap what rises in `<Reveal>`. Lab is out of the bar since WT-57; `/lab` still answers.
- **Footer:** Metrics, Library, Settings, and the sky's credit line ("Sky: NASA, ESA, CSA, STScI, JPL-Caltech"; full credits in `web/public/sky/CREDITS.md`).

## Shape, elevation, motion

- **Radius by hierarchy:** `rounded-control` (6px), `rounded-panel` (10px), `rounded-sheet` (14px), `rounded-tile` (18px). Fully round only for removable or toggleable chips.
- **Elevation:** a card has a top highlight (`shadow-card`); a lifted panel adds a ring and a soft shadow (`shadow-lift`); `shadow-overlay` is for the drawer, popovers, dialogs and a panel being dragged.
- **Focus:** `--focus-ring` gives a 2px paper gap, then 2px of the highlight, on `:focus-visible`.
- **Motion** follows `docs/design/MOTION.md`; its tokens are written once in `lib/motion/tokens.ts`, and changing one is a change to MOTION.md §2.

| Duration | ms | Use |
|---|---|---|
| `instant` | 80 | Press, toggle |
| `fast` | 160 | Hover colour, focus ring |
| `base` | 240 | Enter, exit, route crossfade |
| `slow` | 400 | Panel, sheet, plan step tick |
| `scene` | 700 | First-load reveal of the hero, words 160 ms apart |
| `ambient` | 2,400+ | Sky fade-in; twinkle every 6 to 18 s; constellation draw 3.2 s |

| Curve | cubic-bezier | Use |
|---|---|---|
| `standard` | 0.2, 0, 0, 1 | Moves within the screen |
| `enter` | 0.05, 0.7, 0.1, 1 | Arriving |
| `exit` | 0.3, 0, 0.8, 0.15 | Leaving |
| linear | — | Anything scrubbed by scroll |

| Spring | stiffness / damping / mass | Use |
|---|---|---|
| `follow` | 60 / 20 / 1 | The sky leaning to the cursor |
| `scroll` | 120 / 30 / 1 | Smoothing scroll progress |
| `lift` | 260 / 24 / 1 | Exhibit growth, button hover |
| `tilt` | 180 / 22 / 1 | Exhibit tilt and spotlight (Home only) |
| `settle` | 140 / 18 / 1 | Release on pointer leave |

- `tokens.css` keeps WT-23's CSS durations for the kit's own transitions (`--dur-quick` 120 ms, `--dur-tick` 200 ms, `--dur-changed` 1,500 ms and others): a count ticks when an edit or a new close changes it (`CountTick`), and a row an edit brought in gets `.entered`.
- **No tilt or growth outside Home** (WT-62). Nothing moves on its own except the sky, and there is no fake live ticking.
- **Reduced motion** (the system setting, or Settings' switch: `glint.motion = "reduce"` → `data-motion="reduce"` before first paint) shows one settled frame: a still sky, every reveal shown (WT-58). `useReducedMotion()` honours both.

## Craft rules

These are binding; the full wording is in the Visual standard.
- **Nested corners:** inner radius = outer − padding (`rounded-in-sheet`; `.in-sheet` does it for panels inside the drawer).
- **Borders:** `line` and `line-strong` are ink with alpha, never solid hexes, in every theme.
- **Colour:** tokens are OKLCH. Gradients interpolate `in oklch`.
- **Icons:** only `Icon` / `IconSwap`, 1em, stroke matched to the text weight (`weight={400|500|600}`). `grip` is the drag handle.
- **Horizontal scrollers:** `FadeScroller` or `useScrollEdges` + `.fade-x` (`.fade-x-end` for tables with a sticky first column).
- **Viewport units:** `dvh` only.
- **Depth comes from surfaces**: well, then ground, paper, dune and raised, each a step lighter; `shadow-card` and `shadow-lift` add the edge.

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
| `Tabs` | WAI-ARIA tabs, controlled (so the tab can live in the URL); ←/→/Home/End; the highlight's underline marks the selected tab. |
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

- Text meets 4.5:1 and controls, focus and no-data bars meet 3:1, in Night, Assay and Paper (`tokens.test.ts`).
- axe runs on every page, stubs included, in both themes at 1440 and 390 wide (`e2e/a11y.spec.ts`).
- Table headers have `scope`; sortable headers use `aria-sort`.
- No information depends on colour alone. Changes carry a sign and an arrow, nulls have glyphs, pass/fail carries ✓/✗ and words, and every chart has a text alternative built from its numbers.
