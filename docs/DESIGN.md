# Glint design

> **Status: proposal.** Copied from SPEC §3.4 in WT-00; WT-05 finalizes it.

**Concept: "the sluice."** The market is a riverbed. Filters are sieve trays, and what survives catches the light. The sieve bar is drawn as stacked trays that narrow at each step, with counts on each tray. Results that newly entered since your last run get a single soft glint shimmer (once only, and never with reduced motion).

| Token | Use | Proposed value |
|---|---|---|
| `bg` | Page | Near-black slate `#0E1114` |
| `surface` | Panels | Wet stone `#171C21` |
| `surface-2` | Raised and hover | `#202830` |
| `line` | Dividers | `#2C343C` |
| `text` | Primary text | Quartz `#E8E6E1` |
| `text-muted` | Secondary | `#9AA3AB` |
| `accent` | Glints, focus, primary actions | Gold `#E3B341` |
| `accent-2` | Links, secondary | River teal `#3C8D93` |
| `pos` / `neg` | Up and down values | Green and red pairs tuned for color-blind safety. **Never color alone**: always a sign or arrow too |
| `warn` | Stale, mock banner | Amber |

- **Type:** a crisp grotesk for the UI (Geist or Inter), and a mono for formulas and tickers (Geist Mono or JetBrains Mono). Tabular numerals in all tables.
- **Density:** a compact/comfortable toggle. The default is compact, at 32 px rows.
- **Light theme:** required (quartz background, slate text, darker gold).
- **Motion:** 150–200 ms ease-out. Only the sieve and new-entrant glint animate, and `prefers-reduced-motion` turns both off.
- **Charts:** Recharts sparklines. The palette has to pass a color-blind check. No 3D, no gradients on data.
