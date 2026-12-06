// Every nav entry and route Glint has (docs/design/HANDOFF.md §3), registered once so later
// worktrees fill pages without touching the shell. A route whose page isn't built yet shows a
// stub that says what the page will hold and which worktree builds it.

import type { ForestPhoto } from "@/lib/forest";

export type NavEntry =
  | { kind: "link"; label: string; href: string; match: (path: string) => boolean }
  /** Research has no index page: the entry opens ⌘K to pick a company. */
  | { kind: "search"; label: string; match: (path: string) => boolean };

const under =
  (...prefixes: string[]) =>
  (path: string) =>
    prefixes.some((p) => path === p || path.startsWith(`${p}/`));

/** The top bar, in HANDOFF.md §3 order. Library covers the reference pages under it. */
export const NAV_MAIN: NavEntry[] = [
  { kind: "link", label: "Screener", href: "/screener", match: under("/screener") },
  { kind: "search", label: "Research", match: under("/research") },
  { kind: "link", label: "Pitches", href: "/pitches", match: under("/pitches") },
  { kind: "link", label: "Calls", href: "/calls", match: under("/calls") },
  { kind: "link", label: "Fund", href: "/fund", match: under("/fund") },
  { kind: "link", label: "Library", href: "/library", match: under("/library", "/saved", "/presets", "/metrics", "/about") },
  { kind: "link", label: "Lab", href: "/lab", match: under("/lab") },
];

export const NAV_SETTINGS: NavEntry = { kind: "link", label: "Settings", href: "/settings", match: under("/settings") };

/** Narrow screens: the same entries, plus Settings, from the bar's Menu. */
export const NAV_ALL: NavEntry[] = [...NAV_MAIN, NAV_SETTINGS];

/** The four doors of the Library (and the footer's links). */
export const LIBRARY_DOORS: { label: string; href: string; photo: ForestPhoto; what: string }[] = [
  { label: "Saved", href: "/saved", photo: "saved-trail", what: "Your screens and watchlists, and how each screen's results changed build by build." },
  { label: "Presets", href: "/presets", photo: "presets-cones", what: "Ready-made screens, each saying how much of the universe it keeps and what it misses." },
  { label: "Metrics", href: "/metrics", photo: "metrics-leaf", what: "All 71 metrics: formula, the filing tags behind it, what it tells you and how it can mislead." },
  { label: "How Glint works", href: "/about", photo: "library-old-growth", what: "Where the numbers come from, what is excluded and why, and what Glint will not do." },
];

/** Routes registered ahead of their pages: title, forest photo, what the page will hold. */
export const STUBS: Record<string, { title: string; photo: ForestPhoto; builtIn: string; what: string }> = {
  "/pitches": { title: "Pitches", photo: "pitch-clearing", builtIn: "WT-47", what: "Long and short pitches made from a research report, with PowerPoint and print exports." },
  "/pitches/[id]": { title: "Pitch", photo: "pitch-clearing", builtIn: "WT-47", what: "One pitch on its canvas. Every number comes from the research digest." },
  "/fund": { title: "Your fund", photo: "home-tall-trees", builtIn: "WT-48", what: "Positions, value against SPY, exposure against the mandate's limits, and the decision ledger. Paper money only." },
  "/fund/room": { title: "Agent room", photo: "room-mushrooms", builtIn: "WT-48", what: "Debates between the analyst, the risk manager and the portfolio manager, each turn shown after it passes grounding." },
  "/fund/room/[id]": { title: "Debate", photo: "room-mushrooms", builtIn: "WT-48", what: "One debate: the turns, the mandate checks, and your decision." },
  "/research/[ticker]/filing": {
    title: "Annual report",
    photo: "filing-falls",
    builtIn: "A follow-up to WT-45",
    what: "The company's latest 10-K read from most to least important: what moved this year, where revenue comes from, cash and debt, risk factors, and the filing's own text. The engine reads filings already (glint text); it needs an API route before this page can show them.",
  },
  "/settings": { title: "Settings", photo: "settings-roots", builtIn: "WT-51", what: "The mandate, the autonomy gate, this month's model spend against the budget, appearance and data." },
  "/saved": { title: "Saved screens", photo: "saved-trail", builtIn: "WT-51", what: "Saved screens and watchlists, with each screen's run history per build." },
  "/lab": { title: "Lab", photo: "home-teal-mist", builtIn: "WT-49", what: "Labelled previews of what is being built next, replaying recorded sample data." },
};
