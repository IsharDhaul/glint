# Glint design handoff

Approved by Ishar on 6 Dec 2026. This file is the design source of truth for worktrees WT-40 to WT-51.
Where it disagrees with `docs/DESIGN.md`, `docs/design-direction.md` or PLAN.md §4.9, this file wins.

Visual reference (twelve artboards): https://claude.ai/artifact/TGEhwMrBA9Zytsa2E67jWD
Full plan: https://claude.ai/artifact/TMpfry893Pq4ZKx4UyabUv

## 1. Positioning

- Headline: "Your personal agentic hedge fund".
- Paper money is stated once on Home ("Runs on paper money today. Real capital is on the roadmap.") and in every footer ("Educational tool. Not investment advice. Paper money only.").
- CLAUDE.md principle 14 is unchanged: nothing in Glint can move real money.
- No logo. The wordmark is the word "Glint" in Cormorant Garamond Bold, ink colour.

## 2. Tokens (Night theme; keep the existing role names)

Colour, as OKLCH (hex for reference):

| Token | Value | Hex |
| --- | --- | --- |
| `well` (new) | 12% 0.016 160 | #020704 |
| `ground` | 15% 0.018 160 | #050E09 |
| `paper` | 19% 0.020 160 | #0C1711 |
| `raised` (new) | 23% 0.022 160 | #142019 |
| `ink` | 94% 0.025 90 | #F2EBD9 |
| `ink-soft` | 84% 0.030 90 | #D2CAB5 |
| `muted` | 70% 0.025 100 | #A29F8E |
| `brand` | 88% 0.075 92 | #E9D79F |
| `hand` | 74% 0.14 295 | #B298F9 |
| `pos` | 76% 0.10 250 | #7FB6EE |
| `neg` | 76% 0.13 38 | #F79273 |
| `caution` | 78% 0.13 70 | #ECA851 |
| `line` / `line-strong` | ink at 9% / 38% | |
| `agent-analyst` / `agent-risk` / `agent-pm` (new) | | #7CC7D6 / #F0A8A0 / #B9CF8A |

Rules: brand gold stays under about 5% of any screen and never marks status. Hand (violet) is only focus, selection and the user's edits. Up is blue, down is vermilion, caution is amber, each with a sign or icon and a word. Every text pair must pass `tokens.test.ts` at 4.5:1.

The light theme (Assay) is kept for later (Ishar, 2026-12-07; nothing built): derive it from the same hues when it is made.

Type:

| Role | Family | Notes |
| --- | --- | --- |
| Wordmark | Cormorant Garamond 700 | 34px in the top bar, 26–28px in footers |
| Headlines, report prose | Fraunces 500 | hero 88/88, page title 56–72, section 44–52, report body 18/30 |
| Interface text | Atkinson Hyperlegible Next 400/600 | body 15/22, meta 12/16 |
| Figures | IBM Plex Sans, tabular | headline figures 40/44 at 600 |
| Ids, formulas | IBM Plex Mono | accessions, tags, formulas only |

Shape and depth: radius 6 (controls), 10 (cards), 14 (lifted panels and photo tiles), 18 (large photo tiles). Cards are `paper` with a 1px `line` border and a top inner highlight (ink 6%). Lifted panels are `raised` with a top highlight (ink 10%), a 1px ring (ink 10%) and a `0 30px 80px` black 60% shadow. Charts sit in `well`.

Motion (replaces the old rules):

1. Motion shows a change: something arrived, moved or was recalculated.
2. Real figures change only when a build or a close lands, or the user edits something.
3. A preview may replay recorded sample data only while on screen, with an Illustrative or Fictional label, a pause control, and at most three loops.
4. `prefers-reduced-motion` removes all movement; previews show their final frame.
5. Animate only `transform` and `opacity`. No layout animation inside virtualised tables.

Durations: 120ms hover, 220ms panels, 320ms shared-element moves, 400ms number changes, 500ms section reveals (once, 60ms stagger, at most 5 items).

## 3. Shell

A top bar on every page, no side rail:
wordmark, then Screener, Research, Pitches, Calls, Fund, Library, Lab, then a search field ("Search a company ⌘K"), Settings, and a primary button "Open your fund".
Each module page opens with a photo header band (title in Fraunces over the page's forest photo, dark gradient to `ground` at the bottom).
Footer: wordmark left, disclaimer and photo credits right.

Routes:

| Page | Route |
| --- | --- |
| Home | `/` |
| Screener, detail | `/screener`, `/screener/[ticker]` |
| Research report | `/research/[ticker]` |
| Annual report (10-K) | `/research/[ticker]/filing` |
| Pitch deck | `/pitches/[id]` |
| Call reader | `/calls/[id]` |
| Fund, agent room | `/fund`, `/fund/room/[id]` |
| Library, Saved, Presets, Metrics | `/library`, `/saved`, `/presets`, `/metrics` |
| Settings, Lab | `/settings`, `/lab` |

Old URLs must redirect: `/?s=` etc. to `/screener`, `/company/[ticker]` to `/research/[ticker]` (or `/screener/[ticker]` when a screen parameter is present), `/room` to `/fund/room`.

## 4. The forest system

Each page owns one part of the forest. Home uses all of them. Photos are from Unsplash, must be downloaded into `web/public/forest/`, compressed to at most 250 KB each (AVIF or WebP plus a JPEG fallback), and credited in the footer.

Fetch each with `https://images.unsplash.com/photo-<id>?w=2000&q=70&fm=jpg`.

| Page | Forest part | Unsplash photo id | Photographer |
| --- | --- | --- | --- |
| Home hero | Redwoods with light rays | 1614200991676-910c80a78ed4 | Landon Parenteau |
| Home closing | Fog with light rays | 1681498012900-848916b23a73 | elias falero |
| Home "Every number has roots" | Dark fern | 1774464858456-d8552d7fe14a | Jens Riesenberg |
| Home "Where this is going" | Aerial winding river | 1718661934073-ecfd78710651 | Sophie N |
| Home portrait cards | Dark trunks; teal mist; tall dark trees | 1614638964097-20e7104dea3c; 1641667838410-b257ca266e38; 1691268079349-1e22a841a6de | Jérémie Crausaz; Marvin Zettl; Anya Akbari |
| Screener | Forest floor and moss | 1763031596475-9ed158e4cb5e | Tom Wood |
| Research report | Tree rings | 1763306627271-d221bdda232e | Diego Romeo |
| Annual report (10-K) | Waterfall header; waterfall strip; stream strip; stream band; lake | 1656086407297-0779ee11ca2e; 1775644719700-648b3b85d120; 1660613964716-12b8a0223e9a; 1609840628103-7a297a3514d8; 1486162928267-e6274cb3106f | Intricate Explorer; Zheng Z; Eric Brehm; Maarten Reinders; Bryce Evans |
| Pitch deck | Sunlit clearing | 1426170042593-200f250dfdaf | Lukasz Szmigiel |
| Call reader | Mist over evergreens | 1758023822490-d67991c886ca | Dejan Zakic |
| Agent room | Mushrooms on moss | 1600995942515-98058aab6ed1 | Jesse Bauer |
| Fund | Looking up into the canopy | 1658615324653-00fbdaee8a3f | Chris Linnett |
| Library | Old-growth trunks | 1776724985148-83df280d6c47 | Renée Nicole |
| Saved screens | Forest trail | 1786748012490-1fdddb1b52dd | Dylan Taylor |
| Presets | Pine cones | 1603068547984-b6281629e086 | Robert Zunikoff |
| Metrics | Leaf veins | 1716404249529-313292e8b1f2 | Oscar McGlone |
| Settings | Roots | 1560808193-0d6ef54659ad | Matteo Grando |

Photo treatment: always under a dark gradient (ground at 30–70%) so text passes contrast; product panels float on photo tiles (radius 18, padding 44/34). Never put real figures directly on an unshaded photo.

## 5. Page specs (short; the artboards are the reference)

- **Home.** Hero photo, headline, two buttons, the agent-debate panel floating over the photo. Then: "Built on" strip (plain text names, not third-party logos), three tall photo cards (It finds, It reasons, It decides), five numbered steps each with a product panel on its forest tile (Screener, Research, Pitch, Agents, Fund), the call reader, "Every number has roots" band with four real figures from `/api/meta`, "A day in your fund" timeline, question pills, three principles, roadmap over the river photo, closing call to action. Sample previews use fictional tickers and an Illustrative label.
- **Screener detail.** Verdict sentence ("Passed 5 of 5…"), one verdict tile per filter (value, threshold, sector percentile), one flag as a question, a price chart against SPY with revenue, margin, ROIC and P/E panes sharing one crosshair, then closed sections (peers, all 71 metrics, sources), and a sticky next-step bar (Open research report R, Add to fund watchlist W, Compare C).
- **Research report.** Left contents rail, 660px serif report column, right margin of source notes. Lead question, four key figures, Business, "Ten years of growth" drawn as concentric rings (one ring per fiscal year), valuation sliders (server computes), bull and bear, risks. Every figure is a claim chip that opens its source.
- **Annual report (10-K).** Information ordered most to least important: The source (one sentence, four figures), Rapids (what moved this year), Main channel (revenue flow chart to scale), a photo band, Tributaries (by business and region), Pools (cash, debt, buybacks), Undercurrents (risk factors and Glint's questions), Still water (accession, tags, build). A real waterfall photo strip runs down the left margin; type size shrinks down the page.
- **Pitch deck.** Slide strip, 16:9 slide on a dotted `well` canvas, right panel listing the source of every number on the slide, sizing from the mandate, Long/Short toggle, Present, Export PowerPoint.
- **Call reader.** Company list, hedging drawn as fog (blurred areas whose height is hedging words per 1,000), speaker lanes, question markers (answered, partly, deflected), four stat cards, transcript with highlighted hedging words. Fictional label everywhere.
- **Agent room.** Vertical thread of turn cards (Analyst, Risk manager, Portfolio manager) with mandate-check gates between them, each turn listing cited claims; "Your decision" bar with size slider, Reject and Approve; right column of mandate gauges and evidence links. One server-sent event per grounded turn.
- **Library.** Four photo doors (Saved, Presets, Metrics, How Glint works) and recently opened items.
- **Saved screens.** Screens and watchlists with change badges; one screen's run history as markers along a dashed trail (who joined, who dropped out, and why).
- **Presets.** Card grid: name, one line, how much of the universe it keeps, what it misses.
- **Metrics.** Category list and search; one metric opened: formula, a branching tree down to XBRL tags, "Tells you", "Can mislead", coverage; other metrics as rows.
- **Settings.** Mandate (eight limits, versioned), Autonomy gate progress, Model budget, Appearance, Data.
- **Not yet mocked:** the screener list (forest floor) and the fund page (canopy).

## 6. Libraries

Add: `motion`, `@number-flow/react`, `sonner`, `react-resizable-panels`, `@radix-ui/react-{slider,dialog,select,toggle-group,scroll-area,tabs}`, `@fontsource-variable/fraunces`, `@fontsource/cormorant-garamond`.
Remove: `recharts`, `@lucasmarkes/hairline` (if present).
Keep: lightweight-charts (TradingView attribution stays on), visx, TanStack, Floating UI, dnd-kit, the existing command palette and drawer.
Only WT-40 touches `web/package.json`.

## 7. Worktrees

| WT | Name | Needs | Size |
| --- | --- | --- | --- |
| 40 | design-system-v3 | round 0 | L |
| 41 | shell-and-moves (top bar, routes, redirects) | 40 | M |
| 43 | screener-list | 40 | M |
| 46 | call-reader | 40 | M |
| 44 | screener-detail | 40, 43 | L |
| 45 | research-report and annual report | 40, 41 | L |
| 48 | fund and agent room | 40, 41 | L |
| 51 | library, saved, presets, metrics, settings | 40, 41 | M |
| 42 | home | 40, 41, and the module components | L |
| 47 | pitch canvas | 40, 45 | L |
| 49 | lab previews | 40, 42 | M |
| 50 | hardening | all | M |

At most three in flight. Done means: works in mock mode and on a real build; axe clean at 1440 and 390; every flow works by keyboard; reduced motion shows final states; no raw colours; no model call on page load; before-and-after screenshots in the PR; one line per decision in `docs/decisions/`.
