# Glint design

Finalizes SPEC §3.4. The tokens live in `web/src/app/globals.css`, and the living reference is `/dev/kitchen-sink`.
Components use token classes only (`bg-surface`, `text-muted`, `h-row`, …). Never a raw colour.

## Concept: the sluice

The market is a riverbed. Filters are sieve trays, and what survives catches the light.

- **Sieve bar:** one tray per step, left to right. Each tray's inner bar is scaled by √(remaining / universe), so the trays narrow, but late steps stay visible next to a 6,000-company start.
  - The binding step gets a gold border and a `BINDING` label. The label matters because colour is never the only signal.
  - `−k missing` is printed in `warn`.
  - The final tray is marked ◆.
- **Glint:** a row that newly entered since the last run gets one soft gold shimmer (`.glint-new`), once only. Reduced motion shows nothing.

## Colour tokens

Every text token meets **4.5:1** against `bg`, `surface` and `surface-2` in its theme. The contrast is checked by script and recorded in `docs/decisions/WT-05.md`.

| Token | Use | Dark | Light |
|---|---|---|---|
| `bg` | Page | `#0E1114` | `#F4F2EC` |
| `surface` | Panels | `#171C21` | `#FFFFFF` |
| `surface-2` | Raised, hover, table header | `#202830` | `#ECE9E1` |
| `line` | Dividers | `#2C343C` | `#D9D5CB` |
| `line-strong` | Control borders, failing histogram bins | `#3D4751` | `#B9B3A6` |
| `text` | Primary text | `#E8E6E1` | `#14181C` |
| `muted` | Secondary text | `#9AA3AB` | `#55606A` |
| `accent` | Glints, focus rings, primary actions, binding step, tickers | `#E3B341` | `#7A5A0C` |
| `on-accent` | Text on `accent` | `#0E1114` | `#FFFFFF` |
| `accent-2` | Links, OR groups, passing histogram bins, info marks | `#5FB3B9` | `#256A70` |
| `pos` / `neg` | Up / down values | `#3DBE95` / `#F2667A` | `#09694B` / `#B3203C` |
| `warn` | Stale, missing counts, flags | `#F08C3A` | `#A24A00` |
| `banner` / `on-banner` | Mock banner, the same in both themes | `#E0A030` / `#0E1114` | same |

Colour rules:

- `pos` and `neg` are bluish-green against pink-red. They differ in hue *and* in lightness, so they stay apart under deuteranopia. **They are never used alone:** values carry a sign and ▲/▼.
- Gold `accent` means "survived" or "act here". Orange `warn` means "look at this". Don't use one for the other.
- Tints use the token with alpha (`bg-accent/10`, `border-warn/60`). There are no new hexes.
- No gradients on data and no 3D.
- **Charts:** Recharts sparklines, in the drawer and company page only (never in table rows). Series use `accent-2`, with `pos`/`neg` only for signed changes.

## Type

- **UI:** Geist Sans. **Tickers, formulas, XBRL tags, build ids:** Geist Mono. Both are self-hosted through the `geist` package, so builds make no network request.
- Tables and the `.num` class use tabular numerals.
- Text scale:

| Use | Size |
|---|---|
| Section labels | 12 px, uppercase, tracked |
| Body | 14 px |
| Page titles | 24 px |
| Sieve counts | 16 px semibold |

## Density

Density is an attribute on `<html>` (`data-density`), persisted in localStorage. An inline script applies it, and the theme, before first paint.

| Token (class) | Compact (default) | Comfortable |
|---|---|---|
| `--row-h` (`h-row`) | 32 px | 40 px |
| `--ctl-h` (`h-ctl`) | 28 px | 36 px |
| `--cell-x` (`px-cell`) | 8 px | 12 px |
| `--panel-pad` (`p-panel`) | 12 px | 16 px |

## Theme

`data-theme="dark" | "light"`. The first visit follows `prefers-color-scheme`. After that, the stored choice wins.

## Motion

- Transitions run 150–200 ms with the `ease-out` curve.
- Only these animate:
  - the sieve (bar widths, the dimmed loading state)
  - the drawer slide
  - the new-entrant glint
- `prefers-reduced-motion: reduce` turns off every animation and transition globally.

## Components (web/src/components/ui)

| Component | Notes |
|---|---|
| `Button`, `IconButton` | Primary (gold), secondary, ghost. `IconButton` requires a label. |
| `Chip`, `Badge` | Neutral, accent and warn tones. A removable chip has a labelled ✕. |
| `Tooltip` | Opens on hover *and* keyboard focus. The trigger is focusable and linked with `aria-describedby`. |
| `NullValue`, `InfoMark` | "—" for missing, "n/m" for not meaningful, ⓘ for info notes. Each has a reason tooltip built from `lib/notes.ts`. |
| `SieveBar` | Takes the contract's `FunnelStep[]`. Steps are buttons, which `onSelect` uses to scroll to the step's filter. |
| `Histogram` | Takes the contract's `HistogramBin[]` and draws a threshold marker. The pass count comes from the API, never from the browser. |
| `Drawer` | Right side, `role="dialog"`. Esc and the backdrop close it, focus is trapped while open, and focus returns to the opener. |

## Layout

- **Mock banner:** sticky at the top of every page in mock mode, `h-banner`, and it can't be dismissed. Sticky headers and the drawer offset by `top-banner`, which is 0 when there is no banner.
- **Widths:** designed for 1280–1600 px. At 390 px there's no horizontal page scroll. Tables and the sieve scroll inside their own containers, and the top bar wraps.
- **Ticker column:** pinned (sticky left) in the results table.

## Accessibility

- Focus rings are 2 px `accent` with a 2 px offset, on `:focus-visible`.
- Table headers have `scope`, and sortable headers use `aria-sort`.
- No information depends on colour alone: binding has a label, changes have a sign and arrow, and nulls have glyphs.
