// Mock mode's user data (WT-12 endpoints): saved screens, their runs and diffs, watchlists,
// settings and the dashboard layout, held in memory for the page's lifetime (a reload starts
// again from the engine's sample, web/mocks/saved.json, when the handlers seed one; a store
// that is never seeded starts empty, like a fresh user.sqlite). It follows engine/glint/api/routers/{saved,me}.py:
//
// - lists keep insertion order; a run is stored once per build and membership hash, and a run
//   of edited filters on the same build replaces that build's run;
// - deleting a screen or watchlist needs `?confirm=<exact name>` (missing 422, wrong 409);
// - a watchlist ticker must be a mock company and is stored as the mock lists it;
// - runs are evaluated by the mock's screen engine (`run`), so totals match its screens.
//
// Mock mode has one build, so the diff of a screen saved here is the first one: no previous
// build, nothing entered or left. Nothing here invents a company, a value or a past run: the
// sample's earlier runs and its diffs are the engine's own (engine/glint/user/mock.py), served
// as they are for as long as the sample screen's filters are unchanged.

import type { components } from "@/lib/api/types";
import type { Screen } from "@/lib/screen/types";
import { mockEngine, type MockData } from "./generate";

type S = components["schemas"];

export type MockResult<T> = { status: number; body: T } | { status: number; error: S["ErrorCode"]; message: string; path?: (string | number)[] };

export type RunOutcome = { universe_count: number; tickers: string[] };

export type MockUserDeps = {
  buildId: string;
  /** Evaluates a screen over the mock companies. */
  run: (screen: Screen) => RunOutcome;
  /** The mock company's ticker as the build lists it, or null. */
  lookup: (ticker: string) => string | null;
  now?: () => string;
  newId?: () => string;
};

const GRID_COLUMNS = 12;
const NAME_MAX = 120;
const NOTE_MAX = 2000;
const TICKER_MAX = 12;

type StoredRun = S["ScreenRunSummary"] & { hash: string };
type StoredScreen = { id: string; name: string; screen: Screen; created: string; updated: string };
type StoredWatchlist = { id: string; name: string; created: string; items: S["WatchlistItem"][] };

function fail<T>(status: number, error: S["ErrorCode"], message: string, path?: (string | number)[]): MockResult<T> {
  return path ? { status, error, message, path } : { status, error, message };
}

function ok<T>(body: T, status = 200): MockResult<T> {
  return { status, body };
}

/** The engine's membership hash covers dsl_version, universe and filters: the same here. */
export function membershipKey(screen: Screen): string {
  return JSON.stringify([screen.dsl_version ?? 1, screen.universe ?? null, screen.filters ?? null]);
}

function badName(name: unknown, path: (string | number)[]): MockResult<never> | null {
  if (typeof name !== "string" || name.length < 1 || name.length > NAME_MAX) {
    return fail(422, "INVALID_REQUEST", `name must be 1–${NAME_MAX} characters`, path);
  }
  return null;
}

function badNote(note: unknown, path: (string | number)[]): MockResult<never> | null {
  if (note !== null && note !== undefined && (typeof note !== "string" || note.length > NOTE_MAX)) {
    return fail(422, "INVALID_REQUEST", `note must be at most ${NOTE_MAX} characters`, path);
  }
  return null;
}

/** The engine's sample (web/mocks/saved.json): three saved screens with four runs each, the
 * latest diff of each, and two watchlists. */
export type SavedSample = {
  screens: S["SavedScreenListResponse"];
  runs: Record<string, S["ScreenRunListResponse"]>;
  diffs: Record<string, S["ScreenRunDiffResponse"]>;
  watchlists: S["WatchlistListResponse"];
};

export class MockUserStore {
  /** Sample diffs by screen id, each good only while that screen's latest run is the sample's. */
  private sampleDiffs = new Map<string, { runId: string; diff: S["ScreenRunDiff"] }>();
  private seeded = false;
  private screens: StoredScreen[] = [];
  private runs = new Map<string, StoredRun[]>(); // screen id → newest first
  private watchlists: StoredWatchlist[] = [];
  private settings: S["MeSettings"] = { theme: "night" };
  private layouts = new Map<string, S["Layout"]>();
  private readonly now: () => string;
  private readonly newId: () => string;
  readonly owner: S["Owner"];

  constructor(private readonly deps: MockUserDeps) {
    this.now = deps.now ?? (() => new Date().toISOString());
    this.newId = deps.newId ?? (() => crypto.randomUUID().replaceAll("-", ""));
    this.owner = { id: "mock-local-owner", name: "local", is_local: true, created_at: this.now() };
  }

  /** Start from the engine's sample, once. Its runs keep the engine's totals (the whole
   * synthetic universe), which the mock's 300 companies can't reproduce. */
  seed(sample: SavedSample): void {
    if (this.seeded) return;
    this.seeded = true;
    for (const s of sample.screens.screens) {
      const screen = structuredClone(s.screen) as Screen;
      this.screens.push({ id: s.id, name: s.name, screen, created: s.created, updated: s.updated });
      const hash = membershipKey(screen);
      const runs = sample.runs[s.id]?.runs ?? [];
      this.runs.set(s.id, runs.map((r) => ({ ...structuredClone(r), hash })));
      const diff = sample.diffs[s.id]?.diff;
      if (diff && runs[0]) this.sampleDiffs.set(s.id, { runId: runs[0].id, diff: structuredClone(diff) });
    }
    for (const w of sample.watchlists.watchlists) this.watchlists.push(structuredClone(w));
  }

  // ---- /api/me ------------------------------------------------------------------------------

  me(): MockResult<S["MeResponse"]> {
    return ok({ build_id: this.deps.buildId, owner: this.owner });
  }

  getSettings(): MockResult<S["MeSettingsResponse"]> {
    return ok({ build_id: this.deps.buildId, settings: { ...this.settings } });
  }

  putSettings(body: Partial<S["MeSettings"]>): MockResult<S["MeSettingsResponse"]> {
    const themes: S["Theme"][] = ["night", "assay"];
    if (body.theme !== undefined && !themes.includes(body.theme)) {
      return fail(422, "INVALID_REQUEST", `theme must be one of ${themes.join(", ")}`, ["body", "theme"]);
    }
    this.settings = { ...this.settings, ...(body.theme ? { theme: body.theme } : {}) };
    return this.getSettings();
  }

  getLayout(page: string): MockResult<S["LayoutResponse"]> {
    const layout = this.layouts.get(page);
    return ok({ build_id: this.deps.buildId, layout: layout ? structuredClone(layout) : null });
  }

  putLayout(body: S["Layout"]): MockResult<S["LayoutResponse"]> {
    const page = body.page ?? "dashboard";
    const seen = new Set<string>();
    for (const [i, p] of (body.panels ?? []).entries()) {
      if (!(p.x >= 0 && p.x < GRID_COLUMNS && p.y >= 0 && p.w >= 1 && p.w <= GRID_COLUMNS && p.h >= 1)) {
        return fail(422, "INVALID_REQUEST", `panel ${JSON.stringify(p.id)} has an invalid position or size`, ["body", "panels", i]);
      }
      if (p.x + p.w > GRID_COLUMNS) {
        return fail(422, "INVALID_REQUEST", `panel ${JSON.stringify(p.id)} runs off the ${GRID_COLUMNS}-column grid (x + w = ${p.x + p.w})`, ["body", "panels", i, "w"]);
      }
      if (seen.has(p.id)) return fail(422, "INVALID_REQUEST", `panel ${JSON.stringify(p.id)} appears twice`, ["body", "panels", i, "id"]);
      seen.add(p.id);
    }
    const layout: S["Layout"] = { page, panels: structuredClone(body.panels ?? []) };
    this.layouts.set(page, layout);
    return this.getLayout(page);
  }

  // ---- saved screens ------------------------------------------------------------------------

  private saved(s: StoredScreen): S["SavedScreen"] {
    const key = membershipKey(s.screen);
    const last = (this.runs.get(s.id) ?? []).find((r) => r.hash === key);
    return {
      id: s.id,
      name: s.name,
      screen: structuredClone(s.screen) as S["Screen"],
      created: s.created,
      updated: s.updated,
      last_run: last ? summary(last) : null,
    };
  }

  private findScreen(id: string): StoredScreen | MockResult<never> {
    const s = this.screens.find((x) => x.id === id);
    return s ?? fail(404, "UNKNOWN_SCREEN", `No saved screen with id '${id}'`);
  }

  private runOn(s: StoredScreen): StoredRun {
    const key = membershipKey(s.screen);
    const list = this.runs.get(s.id) ?? [];
    const existing = list.find((r) => r.build_id === this.deps.buildId);
    if (existing && existing.hash === key) return existing;
    const out = this.deps.run(s.screen);
    const run: StoredRun = {
      id: existing?.id ?? this.newId(),
      build_id: this.deps.buildId,
      run_at: this.now(),
      universe_count: out.universe_count,
      total: out.tickers.length,
      tickers: [...out.tickers].sort(),
      hash: key,
    };
    this.runs.set(s.id, [run, ...list.filter((r) => r !== existing)]);
    return run;
  }

  listScreens(): MockResult<S["SavedScreenListResponse"]> {
    for (const s of this.screens) this.runOn(s);
    return ok({ build_id: this.deps.buildId, screens: this.screens.map((s) => this.saved(s)) });
  }

  createScreen(body: S["SavedScreenIn"]): MockResult<S["SavedScreen"]> {
    const bad = badName(body?.name, ["body", "name"]);
    if (bad) return bad;
    if (!body.screen) return fail(422, "INVALID_REQUEST", "screen is required", ["body", "screen"]);
    const at = this.now();
    const s: StoredScreen = { id: this.newId(), name: body.name, screen: structuredClone(body.screen) as Screen, created: at, updated: at };
    this.screens.push(s);
    return ok(this.saved(s), 201);
  }

  getScreen(id: string): MockResult<S["SavedScreen"]> {
    const s = this.findScreen(id);
    return "id" in s ? ok(this.saved(s)) : s;
  }

  replaceScreen(id: string, body: S["SavedScreenIn"]): MockResult<S["SavedScreen"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    const bad = badName(body?.name, ["body", "name"]);
    if (bad) return bad;
    if (!body.screen) return fail(422, "INVALID_REQUEST", "screen is required", ["body", "screen"]);
    s.name = body.name;
    s.screen = structuredClone(body.screen) as Screen;
    s.updated = this.now();
    return ok(this.saved(s));
  }

  renameScreen(id: string, body: S["SavedScreenRename"]): MockResult<S["SavedScreen"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    const bad = badName(body?.name, ["body", "name"]);
    if (bad) return bad;
    s.name = body.name;
    s.updated = this.now();
    return ok(this.saved(s));
  }

  deleteScreen(id: string, confirm: string | null): MockResult<null> {
    if (confirm === null) return fail(422, "INVALID_REQUEST", "confirm is required: the exact name of what is being deleted", ["query", "confirm"]);
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    if (confirm !== s.name) return fail(409, "CONFIRMATION_REQUIRED", `To delete the saved screen, confirm with its exact name ('${s.name}')`);
    this.screens = this.screens.filter((x) => x !== s);
    this.runs.delete(id);
    return ok(null, 204);
  }

  duplicateScreen(id: string): MockResult<S["SavedScreen"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    return this.createScreen({ name: `${s.name} (copy)`, screen: s.screen as S["Screen"] });
  }

  listRuns(id: string): MockResult<S["ScreenRunListResponse"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    return ok({ build_id: this.deps.buildId, screen_id: id, runs: (this.runs.get(id) ?? []).map(summary) });
  }

  runScreen(id: string): MockResult<S["ScreenRunResponse"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    return ok({ build_id: this.deps.buildId, run: summary(this.runOn(s)) });
  }

  diff(id: string): MockResult<S["ScreenRunDiffResponse"]> {
    const s = this.findScreen(id);
    if (!("id" in s)) return s;
    const run = this.runOn(s);
    const sample = this.sampleDiffs.get(id);
    if (sample && sample.runId === run.id) return ok({ build_id: this.deps.buildId, diff: structuredClone(sample.diff) });
    // One build in mock mode: there is never an earlier run on another build to compare with.
    return ok({
      build_id: this.deps.buildId,
      diff: { screen_id: id, build_id: this.deps.buildId, previous_build_id: null, comparable: true, entered: [], left: [] },
    });
  }

  exportScreens(): MockResult<S["SavedScreensExportResponse"]> {
    return ok({
      build_id: this.deps.buildId,
      export: {
        format: "glint.saved-screens",
        version: 1,
        exported_at: this.now(),
        screens: this.screens.map((s) => ({ name: s.name, screen: structuredClone(s.screen) as S["Screen"] })),
      },
    });
  }

  importScreens(body: S["SavedScreensExport"]): MockResult<S["SavedScreenListResponse"]> {
    if (body?.format !== "glint.saved-screens" || body.version !== 1 || !Array.isArray(body.screens)) {
      return fail(422, "INVALID_REQUEST", "not a glint.saved-screens version 1 export", ["body"]);
    }
    for (const [i, s] of body.screens.entries()) {
      const bad = badName(s?.name, ["body", "screens", i, "name"]);
      if (bad) return bad; // all or nothing: nothing is stored
      if (!s.screen) return fail(422, "INVALID_REQUEST", "screen is required", ["body", "screens", i, "screen"]);
    }
    const created = body.screens.map((s) => this.createScreen(s)).map((r) => ("body" in r ? r.body : null));
    return ok({ build_id: this.deps.buildId, screens: created.filter((x): x is S["SavedScreen"] => x !== null) }, 201);
  }

  // ---- watchlists ---------------------------------------------------------------------------

  private findList(id: string): StoredWatchlist | MockResult<never> {
    const w = this.watchlists.find((x) => x.id === id);
    return w ?? fail(404, "UNKNOWN_WATCHLIST", `No watchlist with id '${id}'`);
  }

  private wl(w: StoredWatchlist): MockResult<S["WatchlistResponse"]> {
    const items = [...w.items].sort((a, b) => (a.added_at === b.added_at ? (a.ticker < b.ticker ? -1 : 1) : a.added_at < b.added_at ? -1 : 1));
    return ok({ build_id: this.deps.buildId, watchlist: { id: w.id, name: w.name, created: w.created, items: structuredClone(items) } });
  }

  listWatchlists(): MockResult<S["WatchlistListResponse"]> {
    const lists = this.watchlists.map((w) => (this.wl(w) as { body: S["WatchlistResponse"] }).body.watchlist);
    return ok({ build_id: this.deps.buildId, watchlists: lists });
  }

  createWatchlist(body: S["WatchlistIn"]): MockResult<S["WatchlistResponse"]> {
    const bad = badName(body?.name, ["body", "name"]);
    if (bad) return bad;
    const w: StoredWatchlist = { id: this.newId(), name: body.name, created: this.now(), items: [] };
    this.watchlists.push(w);
    const res = this.wl(w);
    return "body" in res ? ok(res.body, 201) : res;
  }

  getWatchlist(id: string): MockResult<S["WatchlistResponse"]> {
    const w = this.findList(id);
    return "id" in w ? this.wl(w) : w;
  }

  renameWatchlist(id: string, body: S["WatchlistIn"]): MockResult<S["WatchlistResponse"]> {
    const w = this.findList(id);
    if (!("id" in w)) return w;
    const bad = badName(body?.name, ["body", "name"]);
    if (bad) return bad;
    w.name = body.name;
    return this.wl(w);
  }

  deleteWatchlist(id: string, confirm: string | null): MockResult<null> {
    if (confirm === null) return fail(422, "INVALID_REQUEST", "confirm is required: the exact name of what is being deleted", ["query", "confirm"]);
    const w = this.findList(id);
    if (!("id" in w)) return w;
    if (confirm !== w.name) return fail(409, "CONFIRMATION_REQUIRED", `To delete the watchlist, confirm with its exact name ('${w.name}')`);
    this.watchlists = this.watchlists.filter((x) => x !== w);
    return ok(null, 204);
  }

  addItem(id: string, body: S["WatchlistItemIn"]): MockResult<S["WatchlistResponse"]> {
    if (typeof body?.ticker !== "string" || body.ticker.length < 1 || body.ticker.length > TICKER_MAX) {
      return fail(422, "INVALID_REQUEST", `ticker must be 1–${TICKER_MAX} characters`, ["body", "ticker"]);
    }
    const badN = badNote(body.note, ["body", "note"]);
    if (badN) return badN;
    const ticker = this.deps.lookup(body.ticker);
    if (ticker === null) return fail(404, "UNKNOWN_TICKER", `No company with ticker '${body.ticker}'`);
    const w = this.findList(id);
    if (!("id" in w)) return w;
    const existing = w.items.find((i) => i.ticker === ticker);
    if (existing) {
      // Re-adding keeps the date added; a new note replaces the old one, no note keeps it.
      if (body.note !== null && body.note !== undefined) existing.note = body.note;
    } else {
      w.items.push({ ticker, note: body.note ?? null, added_at: this.now() });
    }
    return this.wl(w);
  }

  private findItem(w: StoredWatchlist, ticker: string): S["WatchlistItem"] | MockResult<never> {
    const item = w.items.find((i) => i.ticker.toUpperCase() === ticker.trim().toUpperCase());
    return item ?? fail(404, "UNKNOWN_TICKER", `${ticker.trim().toUpperCase()} isn't on this watchlist`);
  }

  noteItem(id: string, ticker: string, body: S["WatchlistItemNote"]): MockResult<S["WatchlistResponse"]> {
    const badN = badNote(body?.note, ["body", "note"]);
    if (badN) return badN;
    const w = this.findList(id);
    if (!("id" in w)) return w;
    const item = this.findItem(w, ticker);
    if (!("ticker" in item)) return item;
    item.note = body.note ?? null;
    return this.wl(w);
  }

  removeItem(id: string, ticker: string): MockResult<S["WatchlistResponse"]> {
    const w = this.findList(id);
    if (!("id" in w)) return w;
    const item = this.findItem(w, ticker);
    if (!("ticker" in item)) return item;
    w.items = w.items.filter((i) => i !== item);
    return this.wl(w);
  }
}

function summary(r: StoredRun): S["ScreenRunSummary"] {
  return { id: r.id, build_id: r.build_id, run_at: r.run_at, universe_count: r.universe_count, total: r.total, tickers: [...r.tickers] };
}

/** The store mock mode serves: runs over the mock companies with the mock's own engine, and
 * watchlist tickers checked against them. */
export function mockUserStore(data: MockData, opts: Pick<MockUserDeps, "now" | "newId"> = {}): MockUserStore {
  return new MockUserStore({
    ...opts,
    buildId: data.meta.build_id ?? "synthetic",
    run: (screen) => {
      const engine = mockEngine(data);
      const ev = engine.evaluate({ ...screen, near_misses: false });
      return { universe_count: ev.universe.length, tickers: Array.from(ev.passing, (i) => engine.store.rows.ticker[i] as string) };
    },
    lookup: (ticker) => data.rows.find((r) => r.ticker.toUpperCase() === ticker.trim().toUpperCase())?.ticker ?? null,
  });
}
