# UI upgrade decisions (branch `ui-upgrade`)

One dated line for each non-obvious choice in the Hallmark, unslop and hairline upgrade. The brief asked for no check-ins, so where something was ambiguous the safest option was taken and recorded here.

## Setup

- 2026-12-05: **The branch starts from `origin/main` at `aab81c7`** (local `main` was two commits behind). `brag-output/` and `glint-ui-upgrade.md` stay untracked and untouched; they are not part of this upgrade.
- 2026-12-05: **`web/node_modules` was stale.** `@dnd-kit/*`, `@floating-ui/react` and `@visx/*` were in the lockfile but not installed, so `/dev/kitchen-sink` returned HTTP 500. Fixed with `npm ci`, which makes no dependency change.
- 2026-12-05: **Hallmark's render tier needs `puppeteer-core`.** It was installed into the session scratchpad and passed as `HALLMARK_PUPPETEER`; it is not a project dependency.
- 2026-12-05: **Theme: Almanac, dealt 1/3** (`docs/ui-audit-before.md` § Theme choice). The user chose to replace the Night/Assay forest, sand and purple values with a dealt Hallmark theme. The theme *names* `night` and `assay` stay because `Theme` is a contract enum (`contracts/enums.py`); only their values change.
- 2026-12-05: **"—" stays the missing-value glyph.** Hallmark gate 19 reads an em dash as copy punctuation. In Glint it is the null marker required by CLAUDE.md principle 3, so the gate is dismissed for it on the record.

## Tokens

- 2026-12-05: **The tokens moved into one shared file, `web/src/app/tokens.css`,** imported by `globals.css`. It holds colour for both themes, type, spacing, widths, rules, radius and motion. `tokens.test.ts` and `tokens.type.test.ts` now read it.
- 2026-12-05: **Almanac's roles mapped onto Glint's names:**
  - Almanac paper (slate) → `ground`, the sheet → `paper`, paper-3 → `dune` (Assay);
  - ink → `ink`, ink-2 → `ink-soft`, muted → `muted`;
  - the ink band → `band` in both themes;
  - Almanac's magenta → `hand` (focus, selection, edits: "the row where the page points"), so magenta stays under 5% of any screen.
  - `brand` (tickers, kept bars, primary buttons) is the ink's own blue-black (Assay) or pale blue (Night), not the magenta, because brand covers far more of a screen than Almanac allows its accent.
- 2026-12-05: **Night is derived by Hallmark's dark-mode recipe:**
  - same hues (245 slate, 350 magenta);
  - surfaces at L 17, 20.5 and 25%, lighter as they rise;
  - ink at the sheet's 93.5%;
  - the magenta lifted to L 66% and chroma 0.17.
- 2026-12-05: **Data colours:**
  - pos is blue (250), neg is red at 35, caution is ochre at 75 to 80;
  - one lightness per theme: 75% Night, 40% Assay;
  - neg sits at hue 35, not Almanac's red-magenta side, so a negative figure never reads as the user's magenta.
- 2026-12-05: **A new `rule` token is Almanac's second rule weight,** the firm 2px line under a head. It is checked ≥ 3:1 like the other structural lines.
- 2026-12-05: **The scroller fade masks use a `--mask-ink` token** instead of `#000` (Hallmark gate 48). A mask reads only alpha, so the colour has no visible effect.
- 2026-12-05: **The anchor test changed with the theme.** "Assay keeps the user's three anchors exact" (forest `#1F3D2B`, sand `#E8DCC4`, purple `#8B5CF6`) became "both themes keep Almanac's anchors" (slate hue 245, the sheet, blue-black ink, magenta at hue 350), because the user chose to replace those anchors. Every contrast rule is unchanged.
- 2026-12-05: **Type:**
  - IBM Plex Sans for words and heads, IBM Plex Mono for figures, tickers and dates;
  - Atkinson Hyperlegible Next leaves the stack. Its package stays in `package.json`, since removing it is a dependency change this upgrade didn't need, but `layout.tsx` no longer imports it.
  - Almanac's Hanken Grotesk and Newsreader aren't installed, and the brief forbids new dependencies, `next/font/google` included (`tokens.type.test.ts` bans a font CDN). Plex is the closest grotesk Glint self-hosts.
- 2026-12-05: **Type scale:**
  - prose goes 15 → 16px, and section heads 16 → 18px;
  - a `text-display` step (32px) is added for the home page;
  - the scale steps by about 1.125 (Hallmark app screens).
- 2026-12-05: **Compact controls go from 28 to 32px** (`--ctl-h`), the bottom of Hallmark's 32 to 40px app range (gate 39b). Phones keep 44px.
- 2026-12-05: **Radius:** panels and sheets are square (0) and controls stay at 2px (Almanac).
- 2026-12-05: **Spacing:**
  - Tailwind's 4px step is the declared scale;
  - named jobs: `px-gutter` (24px), `gap-section` (40px), and the density tokens;
  - widths: `max-w-measure` (36rem) for prose and `max-w-page` (80rem).

## Component kit

- 2026-12-05: **Panels and the KPI strip are Almanac's sheet:**
  - paper under a firm 2px `rule` at the head, with no box border and no radius;
  - table heads sit on paper over the firm rule instead of a dune band;
  - empty states lose the dashed "ghost card" box for a hairline above;
  - errors get a firm rule in `neg` at their head.
- 2026-12-05: **Buttons are Plex Sans 500 and never wrap** (Hallmark 49a). Secondary text goes to ink, and the hairline outline darkens to ink on hover.
- 2026-12-05: **The Real provenance label loses its brand dot** (Hallmark 63, decorative status dot). The word "Real" still says it, and `data-provenance="real"` is unchanged for tests.
- 2026-12-05: **Figures:** `MetricValue` and the `Td num` cell carry `.num`, so every metric value and numeric cell is Plex Mono, tabular.
- 2026-12-05: **The skeleton sheen interpolates in oklab** instead of oklch. Between two near-neutral slates, oklch swung through magenta.
- 2026-12-05: **`--row-hover` mixes in oklab** (found during the unslop pass). Mixed in oklch, two near-grey slates came out with a powerless hue: Chrome serialised `oklch(0.2275 0.019 none)` and painted it as hue 0, so every table row's hover and the loading sheen carried a faint red cast in both themes. The oklab midpoint is the same colour as intended, and the contrast test models it unchanged. The banner hatch's ink mixes in oklab too.

## Routes

- 2026-12-05: **The Screener moved from `/` to `/screener`** (user decision) so `/` can be the home page. `next.config.ts` redirects any `/` request that carries a screener param (`s`, `preset`, `t`, `d`, `c`) to `/screener` with the query kept, so links shared or saved before the move still open their screen. The redirect is 307, not 308, so the move stays reversible. Next re-encodes the query on the way (lz-string's `+` arrives as `%20`); `decompressFromEncodedURIComponent` already maps spaces back to `+`.
- 2026-12-05: **Links repointed to `/screener`:** `shareUrl`, the palette's preset and filter jumps (`onScreener` now means `/screener`), the preset cards, the company page's back link, and the stub pages' "Run a screen in the meantime".
- 2026-12-05: **Tests changed with the route.** The URLs in the e2e specs, the share-link expectations in `url.test.ts`, and the stub link's `href` changed, with no assertion loosened. A new e2e test checks that an old `/?s=…` link opens the same screen on `/screener`.
- 2026-12-05: **Home at `/`:**
  - a short intro: one head, one sentence, and two actions (Open the screener, Find a company);
  - then an index printed on the sheet, one `<section>` per feature with its name, one sentence and its way in;
  - "Ready to use" lists Screener, Research, Presets, Metrics and About;
  - "Not built yet" lists the five registered stubs, in their own words from `nav.ts` `STUBS`;
  - every sentence restates what the feature's own page or stub already says (Hallmark 46a: no invented claim);
  - the home fetches nothing.
- 2026-12-05: **Research has no index page, so its way in is "Find a company"**, which opens the command palette. That is the same entry point the rail's Research item already uses.
- 2026-12-05: **`buttonClass()` is exported from `Button.tsx`,** so a link that leads somewhere can wear the button look without copying its class string.

## Navigation

- 2026-12-05: **Home replaces the rail's Dashboard entry.** WT-34 planned a dashboard at `/`; Home now holds `/`, so the entry is a link to it. The `pending` entry kind stays in `nav.ts` for later worktrees, with nothing using it today. WT-34 can grow Home into its dashboard.
- 2026-12-05: **The rail drops the worktree codes** (WT-31, WT-34 and so on). They are build-process language, not something a reader acts on. An unbuilt entry reads muted and its link says "(not built yet)" to screen readers. The stub pages still name the worktree that builds them, because their e2e test asserts it and that is the page's own statement.
- 2026-12-05: **The rail sits on `ground`, not `paper`,** so the sheet is the only raised surface. The current entry's hand mark is square (Almanac).
- 2026-12-05: **The band keeps "Paper only · no real money" word for word** (principle 14; `shell.spec` asserts it). Only its pill outline goes, for a hairline divider (Hallmark 63, pill badge).
- 2026-12-05: **The footer's "How Glint works" link never wraps mid-phrase** (Hallmark 49a), and its underline follows the home page's link style.
- 2026-12-05: **Favicon: `app/icon.svg`,** the wordmark's tray glyph in the band's colours. It is hex because a favicon can't read the page's tokens; `no-raw-style.test.ts` checks `.tsx` only. It also removes the `/favicon.ico` 404 from every page's console.

## Screener

- 2026-12-05: **Recomposed inside its own structure.** No landmark, region or DOM order moved, so the tests and assistive tech read the screen as before. The screen's name is now the page head: 24px on the ground with a hairline below (18px on phones, where it shares a row), instead of 18px on a paper band.
- 2026-12-05: **The sieve is one ruled sheet:**
  - its trays are equal columns parted by hairlines, at least 8.5rem wide, scrolling past that;
  - no boxed tiles and no chevrons;
  - with no filters, the universe tray alone spans the sheet, as the frame the other trays are read against;
  - counts are Plex Mono 500;
  - the selected tray steps to dune over a magenta underline.
- 2026-12-05: **The sieve's bars animate a clip, not a width** (Hallmark 10a). Each segment is the whole bar clipped to its share, so a change moves the clip's edge. Scaling the segments instead would have stretched the no-data hatch. The first-load fill keeps its `scaleX` keyframes.
- 2026-12-05: **Sheets everywhere the screen shows its work:** Filters, Ranked by, Near misses, the removed list and the empty result are paper under the firm 2px rule. The results head sits on paper with the firm rule under it, drawn as an inset shadow so it stays with the sticky head.
- 2026-12-05: **Alerts carry a rule across the top in `caution` or `neg`,** not a side stripe (Hallmark 3, the coloured side stripe).
- 2026-12-05: **Mono is for figures only.** Before the upgrade `.num` set numbers in Plex Sans, so it was used on counts inside labels too; with Almanac it means Plex Mono.
  - It stays on figures in columns, tickers, dates and the sieve's counts.
  - Counts inside labels ("6 rules", "73 excluded", "227 companies", "removes 198", "(5 results)") are Plex Sans with tabular figures.
  - `MetricValue` sets a word value (a sector, Yes or No) in the words face.
- 2026-12-05: **Controls at 32px** (Hallmark 39b, app range):
  - chips (now square, at the control radius), the sector toggles, the table's sort buttons, the Near misses toggle, the filter row's metric button and number field;
  - a chip's remove button goes from 16 to 24px;
  - the sector toggles show a focus ring (their checkbox is visually hidden).
- 2026-12-05: **The filter aside sticks below the band,** offset by the banner and header tokens. The old fixed `6rem` let it slide 21px under the header.
- 2026-12-05: **The drawer's layer clips its closed panel.** The panel waits off-screen to the right, and the unclipped layer ran 375px past a phone's screen (Hallmark 34).
- 2026-12-05: **No translucent blur:** the tablet filter bar and the compare tray are solid surfaces (the compare tray is paper under the firm rule). The screener's pulsing placeholders use the kit's sheen.
- 2026-12-05: **The agent room's conviction meter** (kitchen sink only today) moves its needle by transform, not `left` (Hallmark 10a).
- 2026-12-05: **The stamp records these:**
  - `copy: verbatim`: the brief asked for visual changes only, so the screens keep their words, and gate 19 reports "—", Glint's null glyph, as a note;
  - waiver 39b: the sieve's trays are tiles, not controls;
  - dismissals: 56 (the results head sticks inside its own scroller), 73 (rows the table virtualises past its scroller's edge are clipped by its overflow, checked by measuring them), 49 (a tray's long text is its tooltip) and 63 (the paper-only disclaimer, kept word for word);
  - F25 answered: on phones and tablets the filters live in the Filters sheet.
  
  The linter can't take a dismissal for a Floor gate, so 56 and 73 still print as FAIL; both are false positives with the evidence above.
- 2026-12-05: **The band's theme switch is 32px a side,** up from 24px (Hallmark 39b). It loses its inner padding so it stands level with the search; the search trigger never wraps (Hallmark 49).

## Research (the company page and drawer)

- 2026-12-05: **What leads is the company's figures.** The company is the page head, 32px, with the ticker in Plex Mono beside the name. Price and market cap sit beneath it in a ruled row (a hairline above, a hairline between them).
- 2026-12-05: **The page sets its sections on two columns at `lg`,** in the same DOM order:
  - the head spans both columns;
  - key metrics (or the screen check) sit beside flags;
  - history and all metrics span both columns;
  - company details sit beside sources.
  
  The drawer keeps its single stack. This settles the audit's 1100px key-metrics list: the list now runs half the width.
- 2026-12-05: **Sheets under the firm rule:** key metrics, the screen check, flags, history and every metric group. Figures in them are Plex Mono, ink, weight 500. The sector-median line keeps its word ("median") in the words face.
- 2026-12-05: **Flags drop the coloured side stripe** (Hallmark 3). A caution flag, and a red-flag preset the company matches, now carry the warning mark in `caution`; other flags carry the info mark in `muted`. Severity is no longer colour alone.
- 2026-12-05: **History charts go from 64 to 80px tall,** and the fiscal-year line from 1.75 to 2px. Their end labels never break inside a period: the drawer had wrapped "TTM to 2025-12" at its hyphen. The chart placeholder is a 12rem sheen, close to the height of the charts that replace it.
- 2026-12-05: **The page runs to the shared `max-w-page`** (80rem) with the `gutter`, like Home, instead of its own `max-w-6xl`.

## Presets

- 2026-12-05: **The three boxed cards across became a ruled list on the sheet** (Hallmark 3, three equal boxed columns). Each preset is one row with its facts in three columns from `lg`: the name, summary and count; what it looks for; what to keep in mind, with what it misses and the source. The whole row still opens the preset in the screener (the stretched link). Every word, count and test hook is unchanged; the e2e test's "card" is now a row (`role="article"`).
- 2026-12-05: **"Open in the screener" loses the chevron glued to it** (Hallmark 63, an arrow glued to link text). It is an underlined cue that darkens with the row's hover, still `aria-hidden`, because the link itself says it.
- 2026-12-05: **The page's measures:** the lede at 36rem (about 62 characters at 16px), the 13px notes at 65ch of their own size (Hallmark 25; they had run 97 to 110 characters a line).
- 2026-12-05: **"Read more" stands 32px** (Hallmark 39b). List bullets are small squares in `muted`, not brand dots. Loading rows are sheen bars inside the same sheet.
- 2026-12-05: **On the record:** waiver 25, because the linter counts a clamped note's full text against its three visible lines (opened, the note runs about 70 characters a line); 73 dismissed, because the lines a note clamps are clipped, not covered, by the Read more button below them.
- 2026-12-05: **Left as found, because of `copy: verbatim`:** the lede still says "unless its card says otherwise", though a preset is now a row.

## Metrics (the dictionary)

- 2026-12-05: **A dictionary set as one:** the boxed card per metric became an entry per ruled row on one sheet. The term sits in a 19rem margin column (its name, category and source, and the copy-link button), with the definition beside it. 19rem is the width the longest name needs at 18px without breaking (Hallmark 49b). On phones the name takes the row's full width and the button drops below it.
- 2026-12-05: **The category tabs take the kit's tab look** (`components/ui/Tabs`): one line under a hairline, the selected tab underlined in the hand's magenta, scrolling sideways on a phone instead of wrapping (Hallmark 49b at 320px).
- 2026-12-05: **"When it misleads" drops its coloured side stripe** (Hallmark 3) for the warning mark in `caution` beside its label. The facts sit under a hairline. Formulas and the n/m notes are square wells in `ground` on the sheet.
- 2026-12-05: **Measures:** the lede 16px at 36rem; what a metric tells you at 36rem; the 13px rules and notes at 65ch of their own size. A targeted entry (`#roic`) keeps the hand's mark at its left edge, now 3px, as the row the page points at.

## About

- 2026-12-05: **A document with its contents beside it.** On wide screens the section list is a ruled contents column (a firm rule at its head, a hairline under each entry) that stays in view as you read. On phones it is the same ruled list above the text, in two columns from `sm`. The reading order is unchanged: the heading, the intro, the contents, the sections. The contents moved out of the `<header>` element to sit beside it, with the same words and links.
- 2026-12-05: **The prose goes from 13px at about 108 characters a line to 16px at the 36rem measure** (Hallmark 25). Tables keep their own width (a table may run past the measure) on paper under the firm rule. The closing note sits at 65ch of its 13px size.
- 2026-12-05: **Jumping to a section no longer hides its heading under the band.** The anchor offset was a fixed 4rem against a 7.3rem sticky band; it now reads the banner and header tokens.

## Stub pages

- 2026-12-05: **The dashed "ghost card" box is gone.** A stub states what the page will hold on the ground under the firm rule, then gives its one action, "Run a screen in the meantime", as a real link in the secondary button's look. The page sits at the measure, left-aligned like every other page.
- 2026-12-05: **"WT-31 builds it (see PLAN.md §5.2)" stays word for word,** though the audit had planned to drop it. The e2e stub tests assert it, the copy is verbatim, and on the stub page it is the page's own statement of who builds it. The worktree code loses its mono figure styling, since it is not a figure.

## Kitchen sink

- 2026-12-05: **The kitchen sink's own demos match the screens they stand for:**
  - the results table has its head on paper over the firm rule, with row hover in `row-hover`;
  - the three states have the firm rule at their head (in `neg` for the error), and loading uses the sheen;
  - the corner note describes square surfaces;
  - the swatches list the new `rule` token;
  - "Stage N" sets only the number in mono.

## Unslop polish (Phase 4)

Unslop ran in its polish mode. The direction comes from the Hallmark theme already in place, not a new one.

- **Product:** a fundamentals-first US stock screener that computes every figure from SEC filings and shows where it came from.
- **Character:** exact, sourced, unhurried.
- **World:** a reference book.
- **Moments:** the sieve and the company's figures.
- **Signature:** the hand's magenta mark where the page points.

Its audit (`references/signs.md`) found no mechanical slop: no pulsing loops, `transition-all`, exclamation marks, emoji, arbitrary pixel values, or pills beyond data marks. Its rounded-corner and radius defaults yield to Almanac's square surfaces, as the brief asked.

- 2026-12-05: **Home:**
  - the "Not built yet" list reads one step quieter than the working features (names in `ink-soft` at 500, descriptions in `muted`, links in `ink-soft`), so the working list leads;
  - the page uses the same padding as every other page, so the content's left edge lines up with the band's text on a phone (it had sat 8px further in) and the first heading sits at the same place on every page.
- 2026-12-05: **Screener:**
  - the Sieve head is 32px tall like the Filters head beside it, so the two sheets' firm rules line up (they sat 8px apart);
  - on phones the screen's name wraps onto a second line instead of truncating ("Quality comp…" beside the Presets and More menus); wide screens still truncate a very long name, with the full name in its title.
- 2026-12-05: **Research:**
  - the history charts no longer stand as four equal tiles (unslop's chart hierarchy; Almanac's "one chart, set large"). On the company page the first series, revenue, leads across the sheet at 160px, with the other three in a row beneath it. A container query decides it, so the narrow drawer keeps its two equal columns. The series are the same four.
  - a chart's legend drops under its name in a narrow column instead of breaking the name ("Share count / change" in the drawer).
- 2026-12-05: **Presets:** each row had three emphasised things (the name, the count and a brand-coloured "Open in the screener" cue). The cue is the row's affordance, not its content, so it reads quiet in `ink-soft` and darkens with the row's hover. "What it misses" takes the same square marker as "Looks for", in `muted`, instead of a round disc.
- 2026-12-05: **Metrics:** the category tabs had their own hairline 20px above the sheet's firm rule (two lines and a gap). They now stand on the sheet they filter, its firm rule their baseline, with the selected tab's magenta underline on it. The rest of the dictionary showed no slop.
- 2026-12-05: **About:** its lists take the square marker in `muted` like the rest of the app (they were round discs). The bold lead-ins ("Tier 1: SEC EDGAR filings.") name their weight, 600 in ink. As bare `<strong>` they asked for 700, a weight Glint doesn't load, so the browser had to fall back.
- 2026-12-05: **Stub pages and the shell: no change.** Unslop found no signs on either.
  - The rail already meets its navigation spacing: 32px rows 2px apart, and the Library label 16px below the list above and 4px above its own items.
  - The stub page is one statement and one action.
  - Its "(see PLAN.md §5.2)" is internal shorthand a reader can't follow, but the copy is verbatim, so it stays and is listed as a leftover.

## Hairline figures (Phase 5)

- 2026-12-05: **`@lucasmarkes/hairline` 0.5.1 is added, pinned exactly like the rest of `web/`'s dependencies.** It is the one new dependency, the exception you chose. It is MIT-licensed, with no dependencies of its own and React 18+ as a peer. Its code makes no network calls (no `fetch`, XHR or beacon in `dist/`). No hairline skill is installed, so it is used as its README describes.
- 2026-12-05: **One wrapper, `components/ui/Figure.tsx`, for every figure:**
  - `aria-hidden` (decoration beside words that say it all; none of the figures used is focusable, so Riffle, the focusable one, is left out);
  - drawn in the theme's tokens through the `.hairline` rule in `globals.css`: the lit part in the hand's magenta, silhouettes `ink-soft`, other strokes `muted`, what recedes `line-strong`, and the plate set to the surface the figure sits on (`on="paper" | "ground"`);
  - loaded on its own with `next/dynamic`, so a page pays only when it shows one, with a 5:4 box held until it draws (and with scripting off);
  - under reduced motion a figure ignores the pointer, and a playing one rests.
- 2026-12-05: **Where the figures stand:**
  - one per Home feature row, chosen for what the feature does: sieve (Screener), loupe (Research), drawer (Presets), format (Metrics), query (About), phone (Calls), laptop (Pitches), vault (Paper fund), hub (Agent room), lockers (Saved screens);
  - each stub page shows its own figure, from `STUBS[route].figure` in `nav.ts`, so Home and the stub share one source (exploded for one pitch, relay for one debate, patch for Settings);
  - the Screener's zero-result sheet shows the sieve;
  - the shared `EmptyState` shows a bare basket by default (the kitchen sink's "No positions yet" shows the vault);
  - the page-level loading states (screener results, company page, presets, metrics) show the belt figure playing.
- 2026-12-05: **Hallmark gate 80 (the drawn illustration) is waived in the stamp,** because you asked for these figures.

## Handoff (paused 2026-12-05 22:06 GMT)

The UI upgrade is moving into its own worktree. A new session continues from this section. Nothing was pushed, rebased or merged, and there is no PR.

### Which brief, which phase

- **This branch is not working through `glint-ui-upgrade.md`.**
  - The root copy is an older draft of `docs/glint-ui-upgrade.md`, whose Phases 0–5 shipped on main in #76 (`4b37626`) before this branch existed. In its terms, this branch is a later visual redesign of what its Phase 4 built, and that brief's Phase 5 (verify) corresponds to Phase 6 below, which has not started.
  - The branch runs the later **Hallmark + unslop + hairline brief**. It was pasted into the session, and the approved plan sits outside the repo, at `~/.claude/plans/pasted-content-id-7f77-do-a-whimsical-umbrella.md`.
- **That brief's phases:**
  1. **Understand.** Audit every screen and choose the theme. ✅ (`docs/ui-audit-before.md`; Almanac)
  2. **Home, navigation and tokens.** Home at `/`, a shared nav on every screen, the tokens in one file, every route verified. ✅
  3. **Redesign each screen** with `hallmark redesign`, visual changes only. ✅ (Screener, Research, Presets, Metrics, About, the stub pages, the kitchen sink)
  4. **Unslop polish** on Home and each screen, the theme and tokens kept. ✅
  5. **Hairline figures** on Home's feature sections and the empty and loading states. **Paused here.** The code is committed: `e01113c` adds the package, `015b71f` places the figures. Its e2e, a11y and render checks have not run.
  6. **Final pass.** A Hallmark audit of the whole app saved as `docs/ui-audit-after.md`, a clean build and run, `.hallmark/log.json` committed, and the final summary. Not started.

### Left, in order

- [ ] **Rebase `ui-upgrade` onto `main`, fetching first.**
  - Per the pause note, the branch is 2 commits behind main, including **CONTRACT #113** (display names; `web/src/lib/api/types.ts` changed). The local `origin/main` ref at pause showed 4 newer commits: #113, #114 (WT-28 fictional calls), #115 (WT-28 status) and #116 (WT-29 research).
  - `git diff --name-only` found no file both sides touched, so the rebase should apply cleanly. `types.ts` arrives already generated from main.
- [ ] **Use `display_name` from the API wherever a company name is shown,** falling back to the client-side `displayName(name)` (`lib/names.ts`) only when it is null. Today's call sites:
  - `components/screener/ResultsTable.tsx` (the name cell; keep `title` on the raw name);
  - `components/screener/NearMisses.tsx`, `components/screener/CompanyDrawer.tsx` and `components/screener/Compare.tsx`;
  - `components/company/CompanyView.tsx` (the page head);
  - `components/ui/TickerPreview.tsx`.
- [ ] **Finish Phase 5's checks** for `015b71f`, then fix what they find:
  - `npx playwright test e2e/states.spec.ts e2e/a11y.spec.ts e2e/shell.spec.ts e2e/landing.spec.ts e2e/kitchen-sink.spec.ts`;
  - the Hallmark render audit on `/`, `/fund`, `/screener?mock=empty` and `/screener?mock=slow`;
  - the figures at 390px, and the loading figures on the company, presets and metrics pages (`?mock=slow`).
- [ ] **Phase 6, the audit:** `sloplint web/src --genre editorial --scope app --render --kept`, with `--url` for every route:
  - `/`, `/screener`, `/screener?preset=quality-compounders`, `/company/SYN0001`, `/presets`, `/metrics`, `/about`;
  - the eight stub routes and `/dev/kitchen-sink`.
  
  Fix every FAIL and REFLEX, then write `docs/ui-audit-after.md` as before against after, per screen. `--kept` needs `.hallmark/before.json`: see "Open" below.
- [ ] **Phase 6, the checks:** `make check`, `npm run build`, and `make e2e` against a production build (`npm run build && npm run start`; dev compiles make some specs flaky). Then `make dev` with a clean console on every route.
- [ ] **Phase 6, the finish review:** Hallmark's review in a fresh-context subagent, which reads `references/review-finish.md` itself, with the before screenshots. Act on its first word.
- [ ] **Phase 6, the log:** run `theme.mjs log --entry '<json>'` (mode redesign, depth full, scope app, theme almanac, waived 39b, 25 and 80) and commit `.hallmark/log.json`.
- [ ] **Phase 6, the summary:** the final summary, in the reply and appended here.
- [ ] **The PR, only when asked:** carry the dependency decision and the ownership note below.

### Open

- **The new web package needs recording.** `@lucasmarkes/hairline` 0.5.1 was added (`e01113c`, pinned, MIT, no dependencies, no network calls), the one exception you chose. Under the worktree rules (`docs/worktrees/README.md` §8.4) only WT-23 adds web packages, so record it as a decision for the PR. It loads as one on-demand chunk (about 213 KB unminified) only on pages that show a figure.
- **Ownership:** the branch edits web paths owned by WT-23 (the shell and kit), WT-27 (saved) and WT-34 (fund and room stubs). Home took `/`, where WT-34 planned its dashboard. Both need their owners' OK in the PR.
- **Hallmark's before-record must be copied over.** `.hallmark/before.json`, `before.txt` and `before/` are gitignored, so they won't travel to a new worktree. Copy them from this checkout's `.hallmark/`, or `--kept` and the finish review have nothing to compare against.
- **The render tier needs `puppeteer-core`.** This session's copy lived in a scratchpad that is gone. Install one outside the repo and pass it as `HALLMARK_PUPPETEER`.
- **Three linter findings are false positives,** dismissed with evidence in the stamp. They still print as FAIL because the linter won't take a dismissal for a Floor gate:
  - 56: the results head sticks inside its own scroller;
  - 73 on the Screener: rows the table virtualises past its scroller's edge are clipped, not covered;
  - 73 on Presets: lines a clamped note hides are clipped, not covered.
- **Copy left as found** (`copy: verbatim`): the Presets lede's "unless its card says otherwise" (a preset is now a row), and the stubs' "(see PLAN.md §5.2)".
- **Fonts:** Atkinson Hyperlegible Next is still in `package.json` but unused, since removing it is a dependency change. Almanac's Hanken Grotesk and Newsreader were replaced by IBM Plex, so no new font packages.
- **Checks at `015b71f`:** `npm run lint`, `npm run typecheck` and `npm test` (574 tests) pass. Nothing is known to fail. The last full e2e run (168 of 168) was at `036ab2b`. Per-screen specs passed after each later commit, a few only on retry because of dev compiles. Still to run on the two Phase 5 commits: e2e, a11y and the render audit.

## Resumed in the worktree

- 2026-12-05: **Rebased onto `origin/main` at `767130b`.** That brings in #113 (CONTRACT: display names), #114 and #115 (WT-28 fictional calls) and #116 (WT-29 research). All 25 commits applied with no conflicts. `npm run lint`, `typecheck` and `test` pass (575 tests). The branch was already pushed as a backup, so `origin/ui-upgrade` now has the pre-rebase history; a later push needs `--force-with-lease`, and none has been made.
- 2026-12-05: **Company names now come from `display_name` (contract #113).**
  - One helper, `shownName()` in `lib/names.ts`, shows the build's `display_name` and falls back to the existing client cleanup of the SEC `name` when it is null. A row the build hasn't cleaned looks exactly as before; `name` stays the filed name (row tooltips, Sources).
  - Used for the results table, near misses, the drawer's title and its position line, the company page head, the ticker preview and the compare tray and sheet.
  - The compare pin reads `display_name` from the same snapshot row as `name`.
  - This is display only: no screen, rank or search changes. The contract note assigns this to WT-27; it is done here because the pause note asked for it, so the PR should say so.
- 2026-12-05: **Phase 5's checks** ran against a production build in mock mode:
  - the states, accessibility, shell, landing, kitchen-sink and pages specs;
  - the Hallmark render audit on `/`, `/fund`, `/screener?mock=empty` and `/metrics`: 0 FAIL.
- 2026-12-05: **A real bug they found: the dictionary's tabs pointed at nothing while loading.** The tabs' `aria-controls="metric-list"` named the list, which the loading block replaced (axe: `aria-valid-attr-value`, critical). The tab panel is now always present, `aria-busy` while loading, with the loading block inside it. Markup only.
- 2026-12-05: **Two 20px controls the 39b waiver had been covering now stand 32px:** Home's "Find a company" link and the near-miss ticker buttons. The waiver's guard says every control is 32px, so it now holds; the sieve's trays remain the only waived item.
- 2026-12-05: **Timeouts under machine load, not faults.** Some specs timed out while two other worktrees' Python suites held the machine at load averages of 20 to 31: axe page scans, and the presets, dictionary and as-of tests waiting for mock data. Each passed when rerun with 1 or 2 workers; the accessibility spec passed 66 of 66 on 2 workers.
  - I briefly excluded `.hairline` from axe and gave the kit-overlays test a 60-second timeout, on a first measurement that the figures made axe six times slower. A warm repeat showed no real difference (1.27s full against 1.42s excluding), so both test changes were reverted: `e2e/` is untouched by this branch.

## Phase 6 (final pass)

- 2026-12-05: **The full Hallmark audit** covered 16 routes against a production build: 6 FAIL and 0 REFLEX, against 15 and 15 before. It is written up in `docs/ui-audit-after.md`.
  - Four of the FAILs are the known false positives (56 twice; 73 on the Screener and on Presets).
  - Two are the kept-record check reading the old Screener at `/`. It moved to `/screener`, so its `/?s=` links, filter field, headings and table figures show as "gone" from `/`. That is on the record in the stamp as a `dropped` line naming the move and the redirect. The linter matched the headings it could; the encoded links can't be listed one by one.
- 2026-12-05: **Phase 6 checks, at `0302709` plus the review fixes:**
  - `make check`: engine 2467 passed and 8 skipped, web 577;
  - the production build has no errors or warnings;
  - full e2e against it: **168/168** on 2 workers;
  - every route, in both themes at 1440 and the main three at 390, loads with a clean console.
- 2026-12-05: **Hallmark's finish review** ran in a fresh-context agent, with the before and after screenshots. Its first word was "fix". Acted on:
  - **Magenta out of the figures:** a figure's lit part is now drawn in ink, since magenta marks where the user points and the figures are decoration;
  - **A lone sieve tray is capped at 20rem:** with no filters, the universe tray had stretched an 800px bar across the sheet, and now reads as the first of a row of trays.
- 2026-12-05: **Review findings kept as decided:**
  - **Primary controls stay brand, not magenta.** The reviewer read the theme's magenta-filled primary from Almanac's control recipe; the Tokens section records why brand covers too much of a screen for the accent.
  - **"The capture is Night only"** came from the reviewer's screenshot set; Assay was checked throughout Phases 3 and 4.
  - **About's phone prose stays 16px:** Hallmark's floor is body text at 16px or more.
- 2026-12-05: **Review findings for the owner** (composition, or new content on Home):
  - Home reads like a feature-list template; lead with something from the product, such as the universe tray and the build line, which means fetching data on Home;
  - on the company page, a single flag beside five key metrics leaves half a column empty; stack the flags under the metrics when there are one or two;
  - the stub page's figure floats beside the column; set it inside the column;
  - what the old pages did better: `/` opened straight into the Screener (your move, with redirects); three preset cards compared side by side in one fold; and a lone flag sat under full-width key metrics.

## Summary (2026-12-05)

- **Theme: Hallmark's Almanac**, dealt 1 of 3 for "a dense, data-heavy stock screener". It replaces the Night/Assay forest, sand and purple; the theme names stay, because `Theme` is a contract enum.
  - Why: a reference book's register suits figures that have to be trusted. It has cool slate stock, a pale printed sheet, blue-black ink, two rule weights, square corners, mono figures right-aligned in columns, and one magenta for where the page points.
  - IBM Plex stands in for Almanac's faces, because the brief allowed no new font packages.
- **Per screen (Phase 3, then unslop in Phase 4):**
  - **Shell:** Home in the rail, no worktree codes, the paper-only disclaimer without its pill, 32px controls, a favicon.
  - **Home (new at `/`):** a short intro, then a ruled index with one row per feature. The Screener moved to `/screener`, and old links redirect.
  - **Screener:** the sieve as a ruled sheet of trays (bars animate a clip), sheets under the firm rule, mono for figures only, 32px controls, the closed drawer clipped on phones.
  - **Research:** the company as the head with figures in a ruled row, two columns of sheets, and the first history series leading.
  - **Presets:** a ruled list instead of boxed cards.
  - **Metrics:** a dictionary with a margin column, tabs standing on the sheet.
  - **About:** a document with a sticky ruled contents column, 16px prose.
  - **Stubs:** a statement under a firm rule, and one real action.
- **What unslop added:** the working features lead on Home; the sheets' rules line up across columns; the Screener's name wraps instead of truncating on phones; one leading history chart; a quieter preset cue; square markers on every list; the tabs on their sheet; and the row-hover red-cast token fix it surfaced.
- **What hairline added:**
  - the figures: one per Home row, one per stub page, the sieve on the zero-result sheet, a basket in `EmptyState`, and a playing belt in the page-level loading states;
  - their behaviour: aria-hidden, in token colours (their lit part in ink after the review), loaded on demand, and still under reduced motion.
- **After the pause:** rebased onto main (#113–#116), and company names come from `display_name`.
- **Leftovers and uncertainties:**
  - the open review findings listed above;
  - the three linter false positives;
  - the hairline package and the ownership of the paths the branch touched, both to be settled in the PR;
  - Atkinson unused but still installed;
  - the verbatim copy that now reads slightly off;
  - `origin/ui-upgrade` still holds the pre-rebase history.
