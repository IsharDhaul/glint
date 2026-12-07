// Recently opened (WT-51): the last few saved screens, watchlists, presets and metrics opened in
// this browser, for the Library page. A convenience kept in this browser only; storage can be
// missing or full, so every read and write is allowed to fail quietly.

export type RecentKind = "Saved screen" | "Watchlist" | "Preset" | "Metric";
export type Recent = { kind: RecentKind; label: string; href: string; at: string };

const KEY = "glint.recent.v1";
const MAX = 8;
const listeners = new Set<() => void>();
let cache: { raw: string | null; items: Recent[] } = { raw: null, items: [] };
const EMPTY: Recent[] = [];

function load(): Recent[] {
  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(KEY);
  } catch {
    return cache.items;
  }
  if (raw === cache.raw) return cache.items;
  let items: Recent[] = [];
  try {
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (Array.isArray(parsed)) items = parsed.filter((x): x is Recent => !!x && typeof x.label === "string" && typeof x.href === "string" && typeof x.kind === "string" && typeof x.at === "string");
  } catch {
    items = [];
  }
  cache = { raw, items };
  return items;
}

/** Newest first, one entry per place. Pure, so it can be tested. */
export function withOpened(items: readonly Recent[], opened: Recent): Recent[] {
  return [opened, ...items.filter((x) => x.href !== opened.href)].slice(0, MAX);
}

/** Note that something was opened. Safe to call anywhere in the browser. */
export function recordOpened(kind: RecentKind, label: string, href: string): void {
  if (typeof window === "undefined") return;
  const next = withOpened(load(), { kind, label, href, at: new Date().toISOString() });
  try {
    window.localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    cache = { raw: cache.raw, items: next }; // storage refused: keep it for this visit
  }
  for (const l of listeners) l();
}

export const recentStore = {
  subscribe(l: () => void) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
  get: (): Recent[] => (typeof window === "undefined" ? EMPTY : load()),
  server: (): Recent[] => EMPTY,
};
