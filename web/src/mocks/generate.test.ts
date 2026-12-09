import { describe, expect, it } from "vitest";
import { DEFAULT_UNIVERSE } from "@/lib/screen/defaults";
import type { Screen } from "@/lib/screen/types";
import { MOCK_DATA } from "./data";
import { MOCK_WARNING, mockCompany, mockCsv, mockExplain, mockDistribution, mockHistoryPoints, mockScreen, mockSearch, responseColumns } from "./generate";
import { loadPresetFiles } from "./presetFiles";
import { mockSnapshot } from "./store";

const MOCK_PRESETS = await loadPresetFiles();

const screen: Screen = {
  dsl_version: 1,
  name: "Test screen",
  filters: {
    op: "and",
    children: [
      { metric: "roic", cmp: "gte", value: 0.15, missing: "fail" },
      { metric: "fcf_yield", cmp: "gte", value: 0.05, missing: "fail" },
      {
        op: "or",
        children: [
          { metric: "revenue_growth_yoy", cmp: "gte", value: 0.05, missing: "fail" },
          { metric: "operating_margin_change_yoy", cmp: "gte", value: 0.02, missing: "fail" },
        ],
      },
    ],
  },
  columns: ["ticker", "name", "market_cap", "roic", "not_a_metric"],
  limit: 50,
  near_misses: true,
};

describe("mockScreen", () => {
  const res = mockScreen(MOCK_DATA, screen);

  it("names one funnel step per top-level filter, with counts that add up", () => {
    expect(res.funnel.map((s) => s.label)).toEqual([
      "Universe",
      "ROIC ≥ 15.0%",
      "FCF yield ≥ 5.0%",
      expect.stringContaining(" OR "),
    ]);
    for (let i = 1; i < res.funnel.length; i++) {
      const prev = res.funnel[i - 1]!;
      const step = res.funnel[i]!;
      expect(step.remaining).toBeLessThanOrEqual(prev.remaining);
      expect(step.removed).toBe(prev.remaining - step.remaining);
      expect(step.removed_missing).toBeLessThanOrEqual(step.removed);
    }
    expect(res.funnel.filter((s) => s.binding).length).toBeLessThanOrEqual(1);
    expect(res.total).toBe(res.funnel.at(-1)!.remaining);
  });

  it("splits the universe step's removed by the first rule each company fails (engine order)", () => {
    const [u, ...filters] = res.funnel;
    const by = u!.removed_by!;
    expect(Object.keys(by)).toEqual(["exchanges", "exclude_kinds", "include_foreign_filers", "include_stale", "include_no_facts", "market_cap_min", "avg_dollar_volume_min"].filter((k) => k in by));
    expect(Object.keys(by)[0]).toBe("exchanges");
    expect(Object.values(by).reduce((a, b) => a + b, 0)).toBe(u!.removed);
    for (const step of filters) expect(step.removed_by ?? null).toBeNull();
    // A wider universe adds no rule for what it no longer applies.
    const wide = mockScreen(MOCK_DATA, { ...screen, universe: { ...DEFAULT_UNIVERSE, include_foreign_filers: true, market_cap_min: null } });
    const wideBy = wide.funnel[0]!.removed_by!;
    expect(wideBy).not.toHaveProperty("include_foreign_filers");
    expect(wideBy).not.toHaveProperty("market_cap_min");
    expect(Object.values(wideBy).reduce((a, b) => a + b, 0)).toBe(wide.funnel[0]!.removed);
  });

  it("returns synthetic rows carrying every requested column, nulls with a reason", () => {
    expect(res.results.length).toBeGreaterThan(0);
    expect(res.results.length).toBeLessThanOrEqual(Math.min(screen.limit, res.total));
    for (const row of res.results) {
      expect(row.ticker.startsWith("SYN")).toBe(true);
      expect(Object.keys(row.values)).toEqual(responseColumns(screen));
      expect(row.values.not_a_metric).toBeNull();
      expect(row.notes.not_a_metric?.code).toBe("MISSING_INPUT");
      for (const [id, v] of Object.entries(row.values)) {
        if (v === null) expect(row.notes[id], `${row.ticker}.${id} is null without a reason`).toBeDefined();
      }
    }
  });

  it("is deterministic per request and says it is a mock", () => {
    expect(mockScreen(MOCK_DATA, screen)).toEqual(res);
    expect(res.warnings).toContain(MOCK_WARNING);
  });

  it("near misses point at a real top-level filter", () => {
    for (const nm of res.near_misses) {
      expect(nm.ticker.startsWith("SYN")).toBe(true);
      expect(res.funnel.some((s) => s.label === nm.failed_label)).toBe(true);
    }
  });


  it("note is set exactly when the compared value is null (CONTRACT #18)", () => {
    // Each screen is built to hit one display path: a small sector (no sector percentile) and a
    // sector median ≤ 0 (a ratio to it isn't meaningful). Plain missing values come from `screen`.
    const one = (filter: Screen["filters"], universe: Partial<NonNullable<Screen["universe"]>>): Screen => ({ ...screen, name: "notes", filters: filter, universe: { ...DEFAULT_UNIVERSE, ...universe } });
    const screens: Screen[] = [
      screen,
      one({ op: "and", children: [{ metric: "operating_margin", cmp: "pct_rank_gte", value: 0.7, within: "sector", missing: "fail" }] }, { sectors_include: ["Capital Markets", "Consumer Staples"], market_cap_min: 1e9 }),
      one({ op: "and", children: [{ metric: "net_debt", cmp: "vs_sector_median_lte", value: 0.8, missing: "fail" }] }, { sectors_include: ["Capital Markets", "Technology"] }),
    ];
    const codes = new Set<string>();
    for (const s of screens) {
      for (const m of mockScreen(MOCK_DATA, s).near_misses) {
        const comparedIsNull = m.value === null || (m.cmp.startsWith("vs_sector_median") && m.threshold === null) || (m.cmp.startsWith("pct_rank") && m.value === null);
        expect(m.note !== null && m.note !== undefined, `${m.ticker} ${m.cmp}`).toBe(comparedIsNull);
        if (m.note) codes.add(m.note.code);
      }
    }
    expect(codes).toContain("SMALL_PEER_GROUP");
    expect(codes).toContain("NEGATIVE_DENOMINATOR");
  });

  it("near misses follow the engine: at most 25, closest first, no-distance last", () => {
    for (let k = 0; k < 10; k++) {
      const list = mockScreen(MOCK_DATA, { ...screen, name: `nm ${k}` }).near_misses;
      expect(list.length).toBeLessThanOrEqual(25);
      const d = list.map((m) => m.distance);
      const firstNull = d.indexOf(null);
      const numeric = (firstNull < 0 ? d : d.slice(0, firstNull)) as number[];
      expect(numeric).toEqual([...numeric].sort((a, b) => a - b));
      if (firstNull >= 0) expect(d.slice(firstNull).every((x) => x === null)).toBe(true);
    }
  });

  it("empty scenario ends at zero with no rows", () => {
    const empty = mockScreen(MOCK_DATA, screen, { empty: true });
    expect(empty.total).toBe(0);
    expect(empty.results).toEqual([]);
  });

  it("ranks 1..n when the screen ranks", () => {
    const ranked = mockScreen(MOCK_DATA, MOCK_PRESETS.find((p) => p.screen.rank)!.screen);
    expect(ranked.results.map((r) => r.rank)).toEqual(ranked.results.map((_, i) => i + 1));
  });

  it("matches the engine's column rules: defaults, categorical fields, rank_score", () => {
    const bare = mockScreen(MOCK_DATA, { dsl_version: 1, name: "bare", limit: 10, near_misses: false });
    expect(Object.keys(bare.results[0]!.values)).toEqual(["ticker", "name", "sector", "market_cap"]);
    expect(bare.results[0]!.values.ticker).toBe(bare.results[0]!.ticker);
    expect(bare.results.map((r) => r.ticker)).toEqual([...bare.results.map((r) => r.ticker)].sort());

    const qc = MOCK_PRESETS.find((p) => p.id === "quality-compounders")!;
    const ranked = mockScreen(MOCK_DATA, qc.screen);
    for (const row of ranked.results) expect(row.values.rank_score).toBe(row.rank_score);
  });

  it("serves the real config/presets files", () => {
    expect(MOCK_PRESETS.map((p) => p.id)).toEqual(expect.arrayContaining(["quality-compounders", "magic-formula", "dilution-watch"]));
  });

  it("every mock preset produces a response", () => {
    for (const p of MOCK_PRESETS) expect(mockScreen(MOCK_DATA, p.screen).funnel[0]!.label).toBe("Universe");
  });
});

describe("other mocks", () => {
  it("distribution bins cover every non-null value", () => {
    const d = mockDistribution(MOCK_DATA, "roic", "universe", null);
    expect(d.bins.reduce((s, b) => s + b.count, 0)).toBe(d.count);
    expect(d.count + d.null_count).toBe(MOCK_DATA.rows.length);
  });

  it("company lookup is synthetic and links nowhere real", () => {
    const ticker = MOCK_DATA.rows[0]!.ticker;
    const c = mockCompany(MOCK_DATA, ticker.toLowerCase())!;
    expect(c.company.kind).toBe("synthetic");
    expect(c.sources.every((s) => !s.url.startsWith("http"))).toBe(true);
    expect(mockCompany(MOCK_DATA, "AAPL")).toBeNull();
  });

  it("search ranks exact before prefix", () => {
    const t = MOCK_DATA.rows[0]!.ticker;
    expect(mockSearch(MOCK_DATA, t).results[0]?.match).toBe("exact");
  });

  it("serves display_name beside the SEC name wherever the API does", () => {
    const shown = new Map(MOCK_DATA.rows.map((r) => [r.cik, r.display_name]));
    const sec = new Map(MOCK_DATA.rows.map((r) => [r.cik, r.name]));
    expect([...shown.values()].every((d) => typeof d === "string" && d.length > 0)).toBe(true);
    const res = mockScreen(MOCK_DATA, screen);
    for (const r of [...res.results, ...res.near_misses]) {
      expect(r.display_name).toBe(shown.get(r.cik));
      expect(r.name).toBe(sec.get(r.cik));
    }
    expect(res.near_misses.length).toBeGreaterThan(0);
    const { meta } = mockSnapshot(MOCK_DATA);
    expect(meta.rows.display_name).toEqual(meta.rows.cik.map((c) => shown.get(c)));
    const first = MOCK_DATA.rows[0]!;
    const c = mockCompany(MOCK_DATA, first.ticker)!;
    expect([c.company.name, c.company.display_name]).toEqual([first.name, first.display_name]);
  });

  it("csv has visible columns, as-of stamps and notes", () => {
    const res = mockScreen(MOCK_DATA, screen);
    const [header, first] = mockCsv(res, screen).split("\n");
    expect(header).toBe("ticker,name,market_cap,roic,not_a_metric,as_of_fundamentals,as_of_prices,notes");
    expect(first).toContain("not_a_metric: MISSING_INPUT");
  });
});

describe("mockExplain", () => {
  it("answers as the API does on a synthetic build: the stored value, no inputs, MISSING_INPUT", () => {
    const row = MOCK_DATA.rows[0]!;
    const company = mockCompany(MOCK_DATA, row.ticker.toLowerCase())!;
    const res = mockExplain(MOCK_DATA, row.ticker.toLowerCase(), "roic");
    expect(res).toEqual({
      build_id: MOCK_DATA.meta.build_id,
      ticker: row.ticker,
      metric: "roic",
      value: company.metrics.roic!.value,
      note: company.metrics.roic!.note ?? null,
      inputs: null,
      inputs_note: { code: "MISSING_INPUT", message: "A synthetic build has no filings to trace" },
    });
    expect(mockExplain(MOCK_DATA, row.ticker, "not_a_metric")).toBe("metric");
    expect(mockExplain(MOCK_DATA, "NOPE", "roic")).toBeNull();
  });
});

describe("mockHistoryPoints", () => {
  it("serves fiscal-year revenue growth as each year's revenue on the year before, from the build's own series", () => {
    const row = MOCK_DATA.rows[0]!;
    const revenue = mockHistoryPoints(MOCK_DATA, row.cik, "revenue_ttm").filter((p) => p.basis === "fy");
    const growth = mockHistoryPoints(MOCK_DATA, row.cik, "revenue_growth_yoy");
    expect(revenue.length).toBeGreaterThan(2);
    // No stored growth series: every point is a fiscal year, and the oldest year (nothing before it) is left out.
    expect(growth.every((p) => p.basis === "fy")).toBe(true);
    expect(growth.map((p) => p.period_end)).toEqual(revenue.slice(1).map((p) => p.period_end));
    growth.forEach((g, k) => expect(g.value).toBeCloseTo(revenue[k + 1]!.value! / revenue[k]!.value! - 1, 12));
  });

  it("answers nothing for a metric the build keeps no history for", () => {
    expect(mockHistoryPoints(MOCK_DATA, MOCK_DATA.rows[0]!.cik, "pe_ttm")).toEqual([]);
    expect(mockHistoryPoints(MOCK_DATA, "0", "revenue_growth_yoy")).toEqual([]);
  });
});
