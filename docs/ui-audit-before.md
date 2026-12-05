# UI audit, before the upgrade (2026-12-05)

This audit was run with Hallmark v2.0.0 against the mock-mode dev server (`NEXT_PUBLIC_GLINT_MOCK=1`, port 3100) on branch `ui-upgrade`, based on `origin/main` at `aab81c7`.

```
node ~/.claude/skills/hallmark/scripts/sloplint.mjs web/src --genre modern-minimal --scope app --render --before --url …
```

The routes rendered were `/`, `/company/SYN0001`, `/presets`, `/metrics`, `/about`, `/calls` (standing in for all eight stubs) and `/dev/kitchen-sink`. The raw output is in `.hallmark/before.txt`. The screenshots are in `.hallmark/before/` at 1280×800, 1440×900, 1920×1080, 1440 full page and 375 full page; git ignores them.

**Totals:** 15 FAIL, 15 REFLEX and 3 WARN across 82 files and 7 URLs. The run recorded 192 links, 24 fields, 146 handlers and 4 test hooks in `.hallmark/before.json`. The redesign is checked against that record with `--kept`.

## The read

- **What it is for.** A dense screener over US companies, using SEC filings as tier 1. You narrow a universe with filters, then read one company's figures with their sources. The users are retail investors and finance students scanning dozens of tickers.
- **What works, and stays:**
  - the sieve (the product's one memorable object);
  - the dense, sortable results table;
  - the as-of line and the provenance on every figure;
  - the synthetic banner;
  - token discipline: no caps or tracking, enforced by `no-raw-style.test.ts`;
  - contrast tested in both themes;
  - the metric dictionary's definitions.
- **What reads as generated:**
  - internal worktree codes (`WT-31`, `WT-34`) shown to users in the rail;
  - a middot-joined pill in the band (`Paper only · no real money`, gate 63);
  - dashed "ghost card" boxes for empty and stub states;
  - three equal boxed cards on Presets;
  - one flat 13px register everywhere, with page heads at 24px barely above body;
  - tickers, primary buttons and headings all in the same sand colour, so nothing leads.
- **What is broken:**
  - two sticky elements collide at `top: 0` on the screener;
  - the screener overflows sideways on a phone;
  - text is painted under a control at 1440;
  - controls are 28px, below the 32px app floor;
  - prose runs 90 to 110 characters a line on About, Metrics and Presets;
  - the footer link wraps on phones;
  - the kitchen sink returned HTTP 500.

## Findings by screen

Tiers: **Floor** must be fixed. **Reflex** is fixed or waived on the record. **Judged** means read from the screenshots.

### Shell (band, rail, footer: every screen)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 34 | Floor | `web/src/app/globals.css:1` | no `overflow-x: clip` on `html` and `body` | add it in the base layer |
| 48 | Floor | `web/src/app/globals.css:281`, `:284`, `:288` | `#000` literal in the scroller fade masks | a mask token (`--mask-ink`) in the token block |
| 63 | Floor (judged) | `web/src/components/layout/AppHeader.tsx:49` | `Paper only · no real money`: middot-joined meta in a pill | plain words, no pill: "Paper money only" |
| 66 | Reflex (judged) | `web/src/components/layout/Rail.tsx:17`, `:34` | worktree codes (`WT-34`, `WT-31`, `WT-27`) on every rail entry: build bookkeeping shown to users | drop the codes from the rail; stubs say "not built yet" on their own page |
| 49b | Reflex | `web/src/components/layout/AppHeader.tsx:75` | footer link "How Glint works" wraps at 375 | `whitespace-nowrap` on the link |
| 42 | Reflex (judged) | `web/src/components/layout/AppHeader.tsx` | no way home: the rail's first entry is a dead "Dashboard" placeholder | a Home entry at `/`, and the wordmark links home |
| 54/67 | pass | the whole app | no eyebrows, no tracked caps (already enforced by `no-raw-style.test.ts`) | keep |

### Screener (`/`, `web/src/components/screener/`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 56 | Floor | `web/src/components/SyntheticBanner.tsx:8` and `web/src/components/screener/ResultsTable.tsx:166` | two `sticky top-0` elements at 1280 (the banner and the table head) | offset the table head by the banner and header height, or confirm it sticks inside its own scroller |
| 34 | Floor | `/` at 375 | a `div.absolute.top-0` runs 375px past the screen, hidden only by the page's clip | contain it under 60rem |
| 73 | Floor | `/` at 1440 | text painted under another element (a `button.flex` over the "20" figure, and a row over "Synthetic Co 002") | give the text its own space |
| 10a | Floor | `web/src/components/ui/SieveBar.tsx:120`, `:124`, `:125` | `transition-[width]` on the sieve bars | `transform: scaleX` with `origin-left` |
| 10a | Floor | `web/src/components/charts/marks.tsx:166` | `transition-[left]` on a marker | `translate-x` |
| 39b | Reflex | `/` at 1440 | controls 28px tall (`h-ctl` in compact density) | 32px controls in compact density, 44px on phones (unchanged) |
| 19 | Floor, dismissed | `web/src/components/screener/FilterPanel.tsx:109`, `FilterRow.tsx:140` | "—" flagged as a dash in copy | **dismissed on the record:** "—" is Glint's missing-value glyph (CLAUDE.md principle 3), not punctuation |
| F25 | Finish | `/` at 375 | 99 words shown at 1440 are hidden on a phone (the empty filter hint) | the hint moves into the phone's filter sheet |
| judged | | the toolbar | `Universe`, `73 excluded`, Presets, CSV and Share sit on one undifferentiated row; the title "Untitled screen" is the same weight as the controls | a clear title row, with actions grouped right |
| judged | | sieve | the sieve, the signature, renders as one small card in a large empty band | give it the width; its trays read as a ruled table |

### Research (`/company/[ticker]`, `web/src/components/company/`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 19 | Floor, dismissed | `web/src/components/company/CompanyView.tsx:139` | "—" flagged | **dismissed:** the missing-value glyph with its reason tooltip (principle 3) |
| judged | | `CompanyView.tsx` | key metrics are a 1100px-wide list with labels far left and values far right (long eye travel) | a two-column ruled table at a reading width, figures right-aligned in mono |
| judged | | `CompanyView.tsx` | the head (ticker, name, price, cap) is small; price and market cap sit under the name with no hierarchy | ticker and name as the page head, figures in a ruled row beneath |
| judged | | sparklines | four equal mini-charts with very faint lines | one rule weight, firmer series line, axis labels in mono |

### Presets (`/presets`, `web/src/app/presets/PresetGallery.tsx`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 25 | Reflex | `PresetGallery.tsx:61`, `:64` | lede and note at 97 and 110 characters a line | cap at 65ch |
| 39b | Reflex | `/presets` at 1440 | 20px "Read more" disclosure buttons | 32px hit area |
| 3 | Reflex (judged) | `PresetGallery.tsx` | three equal boxed cards across, each a tall column of text | a ruled list: one preset per row, its facts in columns, no boxes |

### Metrics (`/metrics`, `web/src/app/metrics/MetricsDictionary.tsx`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 25 | Reflex | `MetricsDictionary.tsx:161`, `:166` | `max-w-prose` paragraphs at about 91 characters a line | `max-w-[65ch]` via a measure token |
| 39b | Reflex | `MetricsDictionary.tsx:73` | 28px search input | 32px |
| 49b | Reflex | `/metrics` at 320 | category tab labels wrap | `nowrap` with a horizontal scroller |
| judged | | each entry | every metric is a boxed card inside the page | ruled entries on the sheet, no boxes |

### About (`/about`, `web/src/app/about/page.tsx`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 25 | Reflex | `about/page.tsx:11` | prose at about 108 characters a line (`max-w-3xl` at 15px) | 65ch measure |
| judged | | contents links | ten underlined links in a run | a ruled contents list beside the text on wide screens |

### Stub pages (`/calls`, `/pitches`, `/pitches/[id]`, `/fund`, `/room`, `/room/[id]`, `/saved`, `/settings`; `web/src/components/layout/StubPage.tsx`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| judged | | `StubPage.tsx:14` | a dashed "ghost card" box carries the page | the statement set as text on the ground, with a firm rule; the next action as a real link |
| judged | | `StubPage.tsx` | "WT-31 builds it (see PLAN.md §5.2)" is internal planning language | keep the fact ("not built yet") and drop the worktree code |

### Kitchen sink (`/dev/kitchen-sink`)

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| render | Floor | `/dev/kitchen-sink` | HTTP 500: `@dnd-kit/*`, `@floating-ui/react` and `@visx/*` missing from `web/node_modules` (stale install, not a code fault) | `npm ci` from the lockfile, with no dependency changes. It renders again after the reinstall. |

### Shared components

| Gate | Tier | Where | Finding | Planned fix |
|---|---|---|---|---|
| 49 | WARN | `web/src/components/layout/CommandPalette.tsx:99` | the search trigger label could wrap | nowrap |
| 49 | WARN | `web/src/components/ui/SieveBar.tsx:105` | long clickable label | nowrap or truncate with a title |
| judged | | `web/src/components/ui/States.tsx:11` | the dashed empty-state box | an empty state set on a ruled sheet with its one action |

## Theme choice: Almanac

`theme.mjs deal --genre modern-minimal --prompt "a dense, data-heavy stock screener …"` dealt three themes (seed `dense-data-heavy-stock-screener-bb25·7c603c62·2026-12-05·r0`):

1. **Almanac**, a reference book: cool slate stock, a pale printed sheet, blue-black ink, mono figures, two rule weights, square corners, one deep magenta. *Fits: figures, tables.*
2. **Console**, graphite instrument panels with amber and blue. *Fits: dark.*
3. **Rim**, warm black, satellite photography, orange signal. *Fits: dark.*

**Picked: Almanac (1/3).** The reasons:
- It is the only dealt theme whose material is the thing Glint is made of: tables of figures from a source document, read for exactness.
- Its authority comes from rules and numerals, not colour. That suits a tool whose first principle is "if a number matters, it comes from the source document".
- It is calm at high density:
  - figures are tabular, right-aligned and lined up to the decimal;
  - one hairline parts rows and one firm 2px rule sits under a head;
  - there are no boxed cards and no shadows.
- It keeps colour for meaning. The one magenta becomes the user's hand (focus, selection, edits). Up, down and caution stay as data colours at one lightness.
- Console and Rim are dark-only and built around an instrument or a photograph. Glint ships a light and a dark theme, and has no photographs.

**How it maps onto Glint:**
- **Theme names.** The `night`/`assay` names stay (`Theme` in `contracts/enums.py`), and so do their labels. Their values become Almanac's dark and light renderings, derived per Hallmark's `dark-mode.md`: same hues, lightness re-stepped, no inversion.
- **Faces.** Almanac names Hanken Grotesk and Newsreader, which are not installed. The no-new-dependencies rule covers fonts, so the stand-ins are the installed IBM Plex Sans (heads and words) and IBM Plex Mono (figures, tickers, dates and ids). Atkinson Hyperlegible Next leaves the type stack.
- **App-screen rules.** The theme lends its palette, faces, rules and surfaces, never its layout. The shell (band, rail, command palette) stays Glint's own.
