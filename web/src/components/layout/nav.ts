// Every nav entry Glint has, registered once (docs/design/DUNE.md and the mock canvas).
// Lab is not in the bar any more (WT-57): its page still answers at /lab; asking Nebula from
// Home takes over its job (WT-59). Calls shows only behind its flag (WT-61, DUNE.md D8).

import { callsEnabled } from "@/lib/features";
import type { Place } from "@/lib/sky";

export type NavEntry =
  | { kind: "link"; label: string; href: string; match: (path: string) => boolean }
  /** Research has no index page: the entry opens ⌘K to pick a company. */
  | { kind: "search"; label: string; match: (path: string) => boolean };

const under =
  (...prefixes: string[]) =>
  (path: string) =>
    prefixes.some((p) => path === p || path.startsWith(`${p}/`));

/** Every top-bar entry, in the mock canvas's order. Library covers the reference pages under it. */
const NAV_ENTRIES: NavEntry[] = [
  { kind: "link", label: "Screener", href: "/screener", match: under("/screener") },
  { kind: "search", label: "Research", match: under("/research") },
  { kind: "link", label: "Pitches", href: "/pitches", match: under("/pitches") },
  { kind: "link", label: "Calls", href: "/calls", match: under("/calls") },
  { kind: "link", label: "Fund", href: "/fund", match: under("/fund") },
  { kind: "link", label: "Library", href: "/library", match: under("/library", "/saved", "/presets", "/metrics", "/about") },
];

/** The top bar. Calls is listed only while its flag is on (WT-61, DUNE.md D8); tests pass the flag in. */
export function navMain(calls: boolean = callsEnabled()): NavEntry[] {
  return NAV_ENTRIES.filter((e) => calls || e.label !== "Calls");
}

export const NAV_MAIN: NavEntry[] = navMain();

export const NAV_SETTINGS: NavEntry & { kind: "link" } = { kind: "link", label: "Settings", href: "/settings", match: under("/settings") };

/** The bar's one primary action: the prompt on Home, where Nebula takes a request. */
export const ASK_NEBULA: NavEntry & { kind: "link" } = { kind: "link", label: "Ask Nebula", href: "/", match: (path) => path === "/" };

/** Narrow screens: the same entries, plus Settings, from the bar's Menu. */
export const NAV_ALL: NavEntry[] = [...NAV_MAIN, NAV_SETTINGS];

/** The footer's links (the mock canvas): Metrics, Library, Settings. */
export const FOOTER_LINKS: { label: string; href: string }[] = [
  { label: "Metrics", href: "/metrics" },
  { label: "Library", href: "/library" },
  { label: "Settings", href: "/settings" },
];

/** The four doors of the Library. `photo` names each door's band (lib/sky.ts); it picks no picture. */
export const LIBRARY_DOORS: { label: string; href: string; photo: Place; what: string }[] = [
  { label: "Saved", href: "/saved", photo: "saved-trail", what: "Your screens and watchlists, and how each screen's results changed build by build." },
  { label: "Presets", href: "/presets", photo: "presets-cones", what: "Ready-made screens, each saying how much of the universe it keeps and what it misses." },
  { label: "Metrics", href: "/metrics", photo: "metrics-leaf", what: "All 71 metrics: formula, the filing tags behind it, what it tells you and how it can mislead." },
  { label: "How Glint works", href: "/about", photo: "library-old-growth", what: "Where the numbers come from, what is excluded and why, and what Glint will not do." },
];
