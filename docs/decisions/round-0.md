# Round 0 decisions (design overhaul plumbing)

One dated line per non-obvious choice. Round 0 lifts the plumbing out of the `ui-upgrade` branch before WT-40 to WT-51 (docs/design/HANDOFF.md) start; the Almanac visuals, the Home page, the hairline package and the line figures stay behind.

## Routes

- 2026-12-06: **The Screener moved from `/` to `/screener`** (from `ui-upgrade` 43b57ab). `next.config.ts` redirects any `/` request that carries a screener param (`s`, `preset`, `t`, `d`, `c`) to `/screener` with the query kept, so links shared or saved before the move still open their screen. 307, not 308, so the move stays reversible. Next re-encodes the query on the way (lz-string's `+` arrives as `%20`); `decompressFromEncodedURIComponent` already maps spaces back to `+`.
- 2026-12-06: **Links repointed to `/screener`:** `shareUrl`, the palette's preset and filter jumps, the preset cards, the company page's back link, the stub pages' link, and the rail entry. E2E URLs and `url.test.ts` expectations followed, with no assertion loosened; a new e2e test checks an old `/?s=…` link.
- 2026-12-06: **`/` without params forwards to `/screener`** (server `redirect` in `app/page.tsx`) until WT-42 builds Home. The Home page from `ui-upgrade` is left out of round 0.

## Tokens

- 2026-12-06: **Tokens live in one shared file, `web/src/app/tokens.css`**, imported by `globals.css` right after Tailwind (the split from `ui-upgrade` ce04784, without its Almanac values). Colour values are unchanged from WT-23; WT-40 replaces them with HANDOFF.md §2. `tokens.test.ts` and `tokens.type.test.ts` read the new file.
- 2026-12-06: **Colour mixes interpolate in oklab, not oklch** (`ui-upgrade` 8096737): `--row-hover`, the banner hatch and the skeleton sheen. Two near-grey surfaces mixed in oklch can come out with a powerless hue that Chrome paints as hue 0, a faint red cast. The midpoint is the same colour as intended.

## Display names

- 2026-12-06: **Company names show `display_name` (contract #113), falling back to the client cleanup of the SEC name** (`ui-upgrade` 824582e). One helper, `shownName()` in `lib/names.ts`, used in the results table, near misses, the drawer, the company page head, the ticker preview and the compare tray and sheet; the compare pin reads `display_name` from the same snapshot row as `name`. `name` stays the filed name (tooltips, Sources). Display only: no screen, rank or search changes. The contract note assigned this to WT-27, which is superseded by WT-40 to WT-51.
