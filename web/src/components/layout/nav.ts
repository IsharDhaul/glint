import type { FigureName } from "@/components/ui/Figure";

// Every route and nav entry Glint will have (PLAN.md §4.9), registered once so later web
// worktrees fill pages without touching the shell. An entry whose page isn't built yet points at
// a stub page naming the worktree that builds it.

export type NavEntry =
  | { kind: "link"; label: string; href: string; match: (path: string) => boolean; builtIn?: string }
  /** No page yet and no route to stub. (None today: Home took "/", where WT-34 planned the
   * dashboard; WT-34 can grow Home into it.) */
  | { kind: "pending"; label: string; builtIn: string }
  /** Research has no index page: the entry opens ⌘K to pick a company. */
  | { kind: "search"; label: string; match: (path: string) => boolean };

const under = (prefix: string) => (path: string) => path === prefix || path.startsWith(`${prefix}/`);

/** The rail's main entries, in the order PLAN.md §5.2 (WT-23 step 3) lists them. */
export const NAV_MAIN: NavEntry[] = [
  { kind: "link", label: "Home", href: "/", match: (p) => p === "/" },
  { kind: "link", label: "Screener", href: "/screener", match: under("/screener") },
  { kind: "search", label: "Research", match: under("/company") },
  { kind: "link", label: "Calls", href: "/calls", match: under("/calls"), builtIn: "WT-31" },
  { kind: "link", label: "Pitches", href: "/pitches", match: under("/pitches"), builtIn: "WT-32" },
  { kind: "link", label: "Fund", href: "/fund", match: under("/fund"), builtIn: "WT-34" },
  { kind: "link", label: "Agent room", href: "/room", match: under("/room"), builtIn: "WT-34" },
];

/** Reference pages and saved work, below the main entries. */
export const NAV_LIBRARY: NavEntry[] = [
  { kind: "link", label: "Saved", href: "/saved", match: under("/saved"), builtIn: "WT-27" },
  { kind: "link", label: "Presets", href: "/presets", match: under("/presets") },
  { kind: "link", label: "Metrics", href: "/metrics", match: under("/metrics") },
  { kind: "link", label: "About", href: "/about", match: under("/about") },
];

export const NAV_SETTINGS: NavEntry = { kind: "link", label: "Settings", href: "/settings", match: under("/settings"), builtIn: "WT-34" };

export const NAV_ALL: NavEntry[] = [...NAV_MAIN, ...NAV_LIBRARY, NAV_SETTINGS];

/** The stub routes this worktree registers, with what each will hold (for the stub pages), and
 * the line figure Home and the stub page show for it (components/ui/Figure). */
export const STUBS: Record<string, { title: string; builtIn: string; what: string; figure: FigureName }> = {
  "/calls": { title: "Calls", builtIn: "WT-31", what: "Fictional earnings calls about fictional companies, with the stress reader. Real companies have no transcript source yet.", figure: "phone" },
  "/pitches": { title: "Pitches", builtIn: "WT-32", what: "Long and short pitches made from a research report, with PPTX and print exports.", figure: "laptop" },
  "/pitches/[id]": { title: "Pitch", builtIn: "WT-32", what: "One pitch and its print layout. Every number comes from the research digest.", figure: "exploded" },
  "/fund": { title: "Paper fund", builtIn: "WT-34", what: "Positions, NAV against SPY, exposure against the mandate's limits, and the decision ledger. Paper money only.", figure: "vault" },
  "/room": { title: "Agent room", builtIn: "WT-34", what: "Debates between the analyst, risk and PM agents, each turn shown after it passes grounding.", figure: "hub" },
  "/room/[id]": { title: "Debate", builtIn: "WT-34", what: "One debate: the turns, the mandate checks, and your decision.", figure: "relay" },
  "/settings": { title: "Settings", builtIn: "WT-34", what: "Theme, the mandate editor, and this month's model spend against the budget.", figure: "patch" },
  "/saved": { title: "Saved screens", builtIn: "WT-27", what: "Saved screens and watchlists, with each screen's run history per build.", figure: "lockers" },
};
