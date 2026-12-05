// Mock mode's user routes (WT-12) behave like engine/glint/api/routers/{saved,me}.py, and a saved
// screen's run agrees with the same screen run on /screen (no invented totals).

import { describe, expect, it } from "vitest";
import type { components } from "@/lib/api/types";
import type { Screen } from "@/lib/screen/types";
import { MOCK_DATA } from "./data";
import { mockScreen } from "./generate";
import { loadPresetFiles } from "./presetFiles";
import { membershipKey, mockUserStore, type MockResult } from "./user";

type S = components["schemas"];

const PRESETS = await loadPresetFiles();

function store() {
  let t = 0;
  let id = 0;
  return mockUserStore(MOCK_DATA, {
    now: () => new Date(Date.UTC(2026, 0, 2, 0, 0, t++)).toISOString(),
    newId: () => `id${++id}`,
  });
}

function body<T>(res: MockResult<T>): T {
  if ("error" in res) throw new Error(`${res.status} ${res.error}: ${res.message}`);
  return res.body;
}

function errorOf<T>(res: MockResult<T>): [number, string] {
  if (!("error" in res)) throw new Error(`expected an error, got ${res.status}`);
  return [res.status, res.error];
}

const preset = PRESETS[0]!;
const screen = preset.screen as S["Screen"];

describe("saved screens", () => {
  it("runs on the list with the same total the screen gives on /screen", () => {
    const s = store();
    for (const p of PRESETS) body(s.createScreen({ name: p.name, screen: p.screen as S["Screen"] }));
    const listed = body(s.listScreens()).screens;
    expect(listed.map((x) => x.name)).toEqual(PRESETS.map((p) => p.name));
    for (const [i, saved] of listed.entries()) {
      const res = mockScreen(MOCK_DATA, { ...(PRESETS[i]!.screen as Screen), limit: 1000 });
      expect(saved.last_run?.total, saved.name).toBe(res.total);
      expect(saved.last_run?.universe_count, saved.name).toBe(res.universe_count);
      expect(saved.last_run?.tickers).toEqual([...res.results.map((r) => r.ticker)].sort());
      expect(saved.last_run?.build_id).toBe(MOCK_DATA.meta.build_id);
    }
  });

  it("stores one run per build and filters; an edit replaces it, a rename keeps it", () => {
    const s = store();
    const { id } = body(s.createScreen({ name: "A", screen }));
    const first = body(s.runScreen(id)).run;
    expect(body(s.runScreen(id)).run).toEqual(first);
    const renamed = body(s.renameScreen(id, { name: "B" }));
    expect(renamed.last_run).toEqual(first);
    const edited: S["Screen"] = { ...screen, filters: { op: "and", children: [{ metric: "roic", cmp: "gte", value: 0.5, missing: "fail" }] } };
    const after = body(s.replaceScreen(id, { name: "B", screen: edited }));
    expect(after.last_run).toBeNull(); // the stored run is of the old filters
    const rerun = body(s.runScreen(id)).run;
    expect(rerun.id).toBe(first.id);
    expect(body(s.listRuns(id)).runs).toHaveLength(1);
  });

  it("columns, sort and limit don't change membership", () => {
    expect(membershipKey({ ...screen, columns: ["ticker"], limit: 5 } as Screen)).toBe(membershipKey(screen as Screen));
  });

  it("has nothing to compare with on its one build", () => {
    const s = store();
    const { id } = body(s.createScreen({ name: "A", screen }));
    expect(body(s.diff(id)).diff).toEqual({
      screen_id: id, build_id: MOCK_DATA.meta.build_id, previous_build_id: null, comparable: true, entered: [], left: [],
    });
  });

  it("deletes only with the exact name, and takes the runs with it", () => {
    const s = store();
    const { id } = body(s.createScreen({ name: "Mine", screen }));
    s.runScreen(id);
    expect(errorOf(s.deleteScreen(id, null))).toEqual([422, "INVALID_REQUEST"]);
    expect(errorOf(s.deleteScreen(id, "mine"))).toEqual([409, "CONFIRMATION_REQUIRED"]);
    expect(s.deleteScreen(id, "Mine").status).toBe(204);
    expect(errorOf(s.getScreen(id))).toEqual([404, "UNKNOWN_SCREEN"]);
    expect(errorOf(s.listRuns(id))).toEqual([404, "UNKNOWN_SCREEN"]);
  });

  it("duplicates as '<name> (copy)' without the runs", () => {
    const s = store();
    const { id } = body(s.createScreen({ name: "A", screen }));
    s.runScreen(id);
    const copy = body(s.duplicateScreen(id));
    expect(copy.name).toBe("A (copy)");
    expect(copy.last_run).toBeNull();
  });

  it("exports then imports to the same screens, all or nothing", () => {
    const s = store();
    for (const p of PRESETS.slice(0, 3)) s.createScreen({ name: p.name, screen: p.screen as S["Screen"] });
    const exported = body(s.exportScreens()).export;
    const t = store();
    expect(body(t.importScreens(exported)).screens).toHaveLength(3);
    expect(body(t.exportScreens()).export.screens).toEqual(exported.screens);
    const bad = { ...exported, screens: [...exported.screens, { name: "", screen }] };
    expect(errorOf(t.importScreens(bad))).toEqual([422, "INVALID_REQUEST"]);
    expect(body(t.listScreens()).screens).toHaveLength(3);
  });

  it("rejects a bad name", () => {
    expect(errorOf(store().createScreen({ name: "x".repeat(121), screen }))).toEqual([422, "INVALID_REQUEST"]);
  });
});

describe("watchlists", () => {
  const ticker = MOCK_DATA.rows[0]!.ticker;

  it("adds mock companies only, as the mock lists them, keeping the date on a re-add", () => {
    const s = store();
    const { id } = body(s.createWatchlist({ name: "W" })).watchlist;
    const added = body(s.addItem(id, { ticker: ` ${ticker.toLowerCase()} `, note: "first" })).watchlist.items;
    expect(added).toEqual([{ ticker, note: "first", added_at: expect.any(String) }]);
    const again = body(s.addItem(id, { ticker })).watchlist.items;
    expect(again).toEqual(added); // no note keeps the note; the date stays
    expect(errorOf(s.addItem(id, { ticker: "NO-SUCH" }))).toEqual([404, "UNKNOWN_TICKER"]);
    expect(body(s.noteItem(id, ticker.toLowerCase(), { note: null })).watchlist.items[0]!.note).toBeNull();
    expect(body(s.removeItem(id, ticker)).watchlist.items).toEqual([]);
    expect(errorOf(s.removeItem(id, ticker))).toEqual([404, "UNKNOWN_TICKER"]);
  });

  it("renames, and deletes only with the exact name", () => {
    const s = store();
    const { id } = body(s.createWatchlist({ name: "W" })).watchlist;
    expect(body(s.renameWatchlist(id, { name: "V" })).watchlist.name).toBe("V");
    expect(errorOf(s.deleteWatchlist(id, "W"))).toEqual([409, "CONFIRMATION_REQUIRED"]);
    expect(s.deleteWatchlist(id, "V").status).toBe(204);
    expect(body(s.listWatchlists()).watchlists).toEqual([]);
    expect(errorOf(s.getWatchlist(id))).toEqual([404, "UNKNOWN_WATCHLIST"]);
  });
});

describe("/api/me", () => {
  it("serves the local owner, merged settings and a validated layout", () => {
    const s = store();
    expect(body(s.me()).owner).toMatchObject({ name: "local", is_local: true });
    expect(body(s.getSettings()).settings).toEqual({ theme: "night" });
    expect(body(s.putSettings({ theme: "assay" })).settings).toEqual({ theme: "assay" });
    expect(errorOf(s.putSettings({ theme: "neon" as S["Theme"] }))).toEqual([422, "INVALID_REQUEST"]);
    expect(body(s.getLayout("dashboard")).layout).toBeNull();
    const panels = [{ id: "funnel", x: 0, y: 0, w: 6, h: 2 }];
    expect(body(s.putLayout({ page: "dashboard", panels })).layout).toEqual({ page: "dashboard", panels });
    expect(errorOf(s.putLayout({ page: "dashboard", panels: [{ id: "a", x: 8, y: 0, w: 6, h: 1 }] }))).toEqual([422, "INVALID_REQUEST"]);
    expect(errorOf(s.putLayout({ page: "dashboard", panels: [...panels, ...panels] }))).toEqual([422, "INVALID_REQUEST"]);
  });
});
