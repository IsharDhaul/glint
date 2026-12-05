# UI audit, after the upgrade (2026-12-05)

This audit used Hallmark v2.0.0. It ran against a **production build** in mock mode (`NEXT_PUBLIC_GLINT_MOCK=1 npm run build && npm run start`, port 3100) of branch `ui-upgrade`, rebased onto `origin/main` at `767130b`. The before record is `docs/ui-audit-before.md`.

```
node ~/.agents/skills/hallmark/scripts/sloplint.mjs web/src --genre editorial --scope app --render --kept --url …
```

The audit rendered 16 routes:

- the Screener's three states: `/`, `/screener` and `/screener?preset=quality-compounders`;
- `/company/SYN0001`, `/presets`, `/metrics` and `/about`;
- all eight stubs: `/calls`, `/pitches`, `/pitches/p-1`, `/fund`, `/room`, `/room/d-1`, `/saved` and `/settings`;
- `/dev/kitchen-sink`.

The before audit rendered 7 routes.

## Totals

| | Before | After |
|---|---|---|
| FAIL (Floor) | 15 | 6: every one a false positive or the Screener's move, below |
| REFLEX | 15 | 0 open; 3 waived on the record (39b, 25, 80) |
| WARN | 3 | 2: the Screener's move, below |
| Kept: handlers | 146 | 146/146 |
| Kept: test hooks | 4 | 4/4 |
| Kept: links | 192 | 178/192: the 14 are the Screener's `/?s=` links, now at `/screener?s=` |
| Kept: fields | 24 | 23/24: the 1 is the Screener's filter field, now on `/screener` |
| Kept: headings | 112 | 107/112 (3 on record), the rest the Screener's |
| Kept: figures | 221 | 172/221: the Screener's table figures, now on `/screener` |

## The six remaining FAILs

| Gate | Route | Finding | Disposition |
|---|---|---|---|
| 56 | `/screener` (twice: empty and preset) | two `sticky top:0` elements: the synthetic banner and the results `thead` | **False positive, dismissed in the stamp.** The head sticks inside the table's own `max-h` scroller, never against the page's banner. The linter takes no dismissal for a Floor gate. |
| 73 | `/screener` | text painted under `div.flex` ("20", "Synthetic Co 002…") | **False positive, dismissed.** These are rows the table virtualises past its scroller's edge, clipped by its overflow and not covered. Measured: the scroller ends at y=1068 and row 21 sits at 1111–1143. |
| 73 | `/presets` | text painted under the Read more button | **False positive, dismissed.** These are the lines `line-clamp-3` hides, clipped and not covered. |
| kept | `/` | links and a field the page had before | **The Screener moved to `/screener`** (your decision; recorded in the stamp). `next.config.ts` redirects every `/?s=`, `/?preset=`, `/?t=`, `/?d=` and `/?c=` link there, an e2e test checks an old link opens the same screen, and the preset and back links now point at `/screener?s=`. |

The two WARNs, headings and figures gone from `/`, have the same cause.

## By screen

| Screen | Before | After |
|---|---|---|
| Shell | No `overflow-x: clip`, `#000` mask literals, a middot pill, worktree codes in the rail, no Home entry, 24px theme switch | Clip and mask tokens. The paper-only disclaimer is kept word for word without its pill (63 dismissed). The rail shows Home with no worktree codes, and unbuilt pages read muted with a screen-reader note. The theme switch is 32px. |
| Screener | Sticky collision, 375px overflow, `transition-[width]` sieve bars, 28px controls, a small sieve in an empty band | The sieve is one ruled sheet whose trays share its width, with bars animating a clip (10a). Controls are 32px. The closed drawer is clipped (34). Mono is for figures only. The zero-result sheet shows the sieve figure. |
| Research | A 1100px key-metrics list, a small head, faint charts | A 32px company head with figures in a ruled row; key metrics beside flags; the first history series leads; flags are marked by shape as well as colour. |
| Presets | Three boxed cards across, 97–110 character lines, a 20px Read more | A ruled list with three columns per preset, notes at 65ch, Read more at 32px, and no arrow glued to the screener cue. 25 is waived for clamped notes. |
| Metrics | A boxed card per metric, 91-character lines, a 28px input, tabs wrapping at 320 | A dictionary set as one: terms in a margin column, tabs standing on the sheet and scrolling, measures capped. |
| About | 13px prose at about 108 characters, a run of contents links | 16px prose at the measure, with a ruled contents column beside it. |
| Stub pages | A dashed ghost box | The statement under a firm rule, one real action, and the page's line figure (80 waived). |
| Kitchen sink | HTTP 500 (a stale install) | Renders, and its demos match the screens they stand for. |

## Waivers, answers and dismissals in the stamp (`web/src/app/globals.css`)

- **Waivers:**
  - 39b: the sieve's trays are tiles, not controls; every control is 32px.
  - 25: the linter divides a clamped note's whole text by its three visible lines.
  - 80: the hairline figures, because you asked for them.
- **Answered:** F25, because on phones the filters live in the Filters sheet. The kitchen sink's 375px table also reports under F25; it is a dev page whose demo table scrolls inside its own frame.
- **Dismissed:**
  - 19: "—" is the null glyph;
  - 56 and 73: the false positives above;
  - 49: a tray's long text is its tooltip;
  - 63: the paper-only disclaimer, kept word for word.
- **Notes:** `copy: verbatim` reports gate 19 as a note.

## Checks at the time of this audit

- **`make check`:** engine 2467 passed, 8 skipped; web 577 passed.
- **`npm run build`:** no errors or warnings.
- **e2e against the production build:** 168/168 on 2 workers. On this shared machine, other worktrees' test suites held the load average at 20–31; with the default 4 workers some specs timed out waiting for mock data, and those passed on rerun. See `docs/decisions/ui-upgrade.md`.
- **Console:** clean on every route in both themes.
- **Finish review:** a fresh-context agent said "fix". The figures' lit part moved to ink, and a lone sieve tray is capped; the rest is recorded in the decisions file.

The before and after screenshots are side by side in `.hallmark/compare.html` (gitignored).
