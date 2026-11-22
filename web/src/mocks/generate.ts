// Shape-correct synthetic responses for mock mode (WT-05 step 2).
//
// These NEVER pretend to filter correctly. Rows are sampled from the synthetic companies by a
// seed derived from the request, funnel steps are named after the request's filters with made-up
// decreasing counts, and the requested columns are present. They exist to exercise UI states.

import type { components } from "@/lib/api/types";
import { describeNode, metricMap } from "@/lib/screen/describe";
import { isGroup, type Condition, type Group, type MetricDefinition, type Screen } from "@/lib/screen/types";
import { hashString, pick, rng, shuffle } from "./rng";

type S = components["schemas"];
export type MockRow = S["ResultRow"];

export type MockData = {
  meta: S["MetaResponse"];
  metrics: MetricDefinition[];
  rows: MockRow[];
};

export const MOCK_WARNING = "Synthetic mock response: rows are sampled, not filtered.";

const SYNTHETIC_MISSING = (metric: string): S["CellNote"] => ({
  code: "MISSING_INPUT",
  message: `Synthetic: ${metric} is not in the mock set.`,
});

// Mirrors the engine (WT-04): `values` holds exactly `screen.columns`, in order, defaulting to
// these; categorical fields come from the row; `rank_score` is filled in after ranking.
export const DEFAULT_COLUMNS = ["ticker", "name", "sector", "market_cap"];
const CATEGORICAL = new Set(["ticker", "name", "sector", "exchange", "kind"]);
export const RANK_SCORE = "rank_score";

export function responseColumns(screen: Screen): string[] {
  return screen.columns && screen.columns.length > 0 ? screen.columns : DEFAULT_COLUMNS;
}

function project(row: MockRow, columns: string[]): MockRow {
  const values: MockRow["values"] = {};
  const notes: MockRow["notes"] = {};
  for (const id of columns) {
    if (CATEGORICAL.has(id)) {
      values[id] = id === "kind" ? "synthetic" : id === "exchange" ? null : row[id as "ticker" | "name" | "sector"];
      if (id === "exchange") notes[id] = SYNTHETIC_MISSING(id);
    } else if (id === RANK_SCORE) {
      values[id] = null;
    } else if (id in row.values) {
      values[id] = row.values[id] ?? null;
      const note = row.notes[id];
      if (note) notes[id] = note;
    } else {
      values[id] = null;
      notes[id] = SYNTHETIC_MISSING(id);
    }
  }
  return { ...row, values, notes, rank: null, rank_score: null, factor_contributions: {} };
}

function sortKey(row: MockRow, by: string): unknown {
  if (by === "ticker" || by === "name" || by === "sector") return row[by];
  return row.values[by] ?? (by in row.values ? null : undefined);
}

function compareValues(a: unknown, b: unknown, dir: "asc" | "desc"): number {
  // Nulls last in both directions, like the API.
  const an = typeof a === "number" || typeof a === "string" ? a : null;
  const bn = typeof b === "number" || typeof b === "string" ? b : null;
  if (an === null && bn === null) return 0;
  if (an === null) return 1;
  if (bn === null) return -1;
  const c = typeof an === "string" || typeof bn === "string" ? String(an).localeCompare(String(bn)) : an - bn;
  return dir === "asc" ? c : -c;
}

export function mockScreen(data: MockData, screen: Screen, opts: { empty?: boolean } = {}): S["ScreenResponse"] {
  const r = rng(hashString(JSON.stringify(screen)));
  const metrics = metricMap(data.metrics);
  const companies = data.meta.universe_counts?.companies ?? data.rows.length;
  const universeCount = Math.round(companies * (0.55 + r() * 0.3));
  const top = screen.filters?.children ?? [];

  // Funnel: universe, then one step per top-level child, each keeping 25–85% of the last.
  const funnel: S["FunnelStep"][] = [
    {
      index: 0,
      label: "Universe",
      filter_path: null,
      remaining: universeCount,
      removed: companies - universeCount,
      removed_missing: Math.round((companies - universeCount) * r() * 0.1),
      binding: false,
    },
  ];
  let remaining = universeCount;
  top.forEach((node, i) => {
    const last = i === top.length - 1;
    const kept = opts.empty && last ? 0 : Math.max(opts.empty ? 1 : 3, Math.round(remaining * (0.25 + r() * 0.6)));
    const removed = remaining - Math.min(kept, remaining);
    funnel.push({
      index: i + 1,
      label: describeNode(node, metrics),
      filter_path: ["filters", "children", i],
      remaining: remaining - removed,
      removed,
      removed_missing: Math.round(removed * r() * 0.3),
      binding: false,
    });
    remaining -= removed;
  });
  const steps = funnel.slice(1);
  if (steps.length > 0) {
    const binding = steps.reduce((a, b) => (b.removed > a.removed ? b : a));
    binding.binding = binding.removed > 0; // engine: no binding step when nothing was removed
  }

  const cols = responseColumns(screen);
  const pool = shuffle(r, data.rows);
  const take = Math.min(screen.limit, remaining, pool.length);
  let results = pool.slice(0, take).map((row) => project(row, cols));

  const ranked = Boolean(screen.rank && screen.rank.factors.length > 0);
  if (screen.rank && ranked) {
    const factors = screen.rank.factors;
    const total = factors.reduce((s, f) => s + f.weight, 0) || 1;
    results = results.map((row) => {
      const score = Math.round(r() * 1000) / 1000;
      const contributions = Object.fromEntries(
        factors.map((f) => [f.metric, Math.round(score * (f.weight / total) * 1000) / 1000]),
      );
      const values = RANK_SCORE in row.values ? { ...row.values, [RANK_SCORE]: score } : row.values;
      return { ...row, values, rank_score: score, factor_contributions: contributions };
    });
    results.sort((a, b) => (b.rank_score ?? 0) - (a.rank_score ?? 0) || a.ticker.localeCompare(b.ticker));
    results = results.map((row, i) => ({ ...row, rank: i + 1 }));
  }
  // Engine default: rank_score desc (best first) when ranked, else ticker asc.
  const sort = screen.sort ?? (ranked ? null : { by: "ticker", dir: "asc" as const });
  if (sort && sort.by !== RANK_SCORE) {
    const { by, dir } = sort;
    results.sort((a, b) => compareValues(sortKey(a, by), sortKey(b, by), dir) || a.ticker.localeCompare(b.ticker));
  } else if (sort?.by === RANK_SCORE && sort.dir === "asc") {
    results.reverse();
  }

  const nearMisses: S["NearMiss"][] = [];
  if (screen.near_misses && top.length > 0) {
    const n = Math.floor(r() * 20) + 3;
    for (const row of pool.slice(take, take + n)) {
      const idx = Math.floor(r() * top.length);
      const node = top[idx] as Condition | Group;
      const cond = firstCondition(node);
      if (!cond) continue;
      nearMisses.push({
        cik: row.cik,
        ticker: row.ticker,
        name: row.name,
        sector: row.sector,
        failed_filter_path: ["filters", "children", idx],
        failed_label: describeNode(node, metrics),
        metric: cond.metric,
        cmp: cond.cmp,
        ...mockNearMissValue(row, cond, metrics.get(cond.metric)?.unit ?? "text", r),
      });
    }
    // Engine order: closest first, no-distance last, then ticker; at most 25.
    nearMisses.sort((a, b) => (a.distance === null ? 1 : 0) - (b.distance === null ? 1 : 0) || (a.distance ?? 0) - (b.distance ?? 0) || a.ticker.localeCompare(b.ticker));
    nearMisses.splice(25);
  }

  return {
    build_id: data.meta.build_id,
    as_of: data.meta.as_of,
    universe_count: universeCount,
    funnel,
    total: remaining,
    results,
    near_misses: nearMisses,
    warnings: [MOCK_WARNING],
  };
}

/**
 * value / threshold / distance / note shaped like the engine's (WT-04, CONTRACT #18):
 * - percentile filters report a percentile; a sector percentile is sometimes null (small sector);
 * - vs-median reports the raw value; the mock has no medians, so the compared value is always
 *   null: NEGATIVE_DENOMINATOR or SMALL_PEER_GROUP for ratio units, SMALL_PEER_GROUP for frac/pp;
 * - distance = |x − t| / |t| (|x| when t = 0), or the nearer bound for between;
 * - `note` is set exactly when the compared value is null (the row's reason, else MISSING_INPUT).
 * The values are the synthetic row's, so they rarely look like a genuine near miss.
 */
function mockNearMissValue(row: MockRow, cond: Condition, unit: S["Unit"], r: () => number): Pick<S["NearMiss"], "value" | "threshold" | "distance" | "note"> {
  const t = cond.value ?? null;
  const smallSector: S["CellNote"] = { code: "SMALL_PEER_GROUP", message: `Synthetic: too few ${cond.metric} values in ${row.sector} for a sector comparison.` };
  if (cond.cmp === "pct_rank_gte" || cond.cmp === "pct_rank_lte") {
    if (cond.within === "sector" && r() < 0.2) return { value: null, threshold: t, distance: null, note: smallSector };
    const pct = Math.round(r() * 1000) / 1000;
    return { value: pct, threshold: t, distance: typeof t === "number" ? Math.abs(pct - t) : null, note: null };
  }
  const raw = row.values[cond.metric];
  const x = typeof raw === "number" ? raw : null;
  if (cond.cmp === "vs_sector_median_gte" || cond.cmp === "vs_sector_median_lte") {
    if (x === null) return { value: null, threshold: null, distance: null, note: missingNote(row, cond.metric) };
    const ratio = unit !== "frac" && unit !== "pp";
    const note: S["CellNote"] =
      ratio && r() < 0.5 ? { code: "NEGATIVE_DENOMINATOR", message: `Synthetic: ${row.sector} median ${cond.metric} is ≤ 0, so a ratio to it isn't meaningful.` } : smallSector;
    return { value: x, threshold: null, distance: null, note };
  }
  const rel = (v: number, at: number) => (at === 0 ? Math.abs(v) : Math.abs(v - at) / Math.abs(at));
  let distance: number | null = null;
  if (x !== null && typeof t === "number") distance = rel(x, t);
  else if (x !== null && Array.isArray(t) && typeof t[0] === "number" && typeof t[1] === "number") distance = Math.min(rel(x, t[0]), rel(x, t[1]));
  const value = raw === undefined ? null : raw;
  return { value, threshold: t, distance, note: value === null ? missingNote(row, cond.metric) : null };
}

/**
 * why_passed shaped like the API (WT-08): a universe outcome at ["universe"], then one outcome
 * per filter leaf with its path. Simple numeric tests are evaluated on the synthetic value so the
 * drawer is self-consistent; percentile, vs-median and categorical tests get a synthetic verdict.
 */
export function mockWhyPassed(row: MockRow, screen: Screen, r: () => number): S["FilterOutcome"][] {
  const out: S["FilterOutcome"][] = [{ filter_path: ["universe"], label: "Universe", passed: true, value: null, sector_percentile: null }];
  const walk = (node: Condition | Group, path: (string | number)[]) => {
    if (isGroup(node)) {
      (node.children ?? []).forEach((ch, j) => walk(ch, [...path, "children", j]));
      return;
    }
    const raw = node.metric === "sector" ? row.sector : row.values[node.metric];
    const v = raw === undefined ? null : raw;
    const t = node.value;
    let passed: boolean;
    if (typeof v === "number" && typeof t === "number" && ["gt", "gte", "lt", "lte"].includes(node.cmp)) {
      passed = node.cmp === "gt" ? v > t : node.cmp === "gte" ? v >= t : node.cmp === "lt" ? v < t : v <= t;
    } else if (typeof v === "number" && Array.isArray(t) && typeof t[0] === "number" && typeof t[1] === "number") {
      passed = v >= t[0] && v <= t[1];
    } else if (v === null) {
      passed = node.missing === "pass" || node.cmp === "is_null";
    } else {
      passed = r() < 0.6;
    }
    out.push({
      filter_path: path,
      label: node.metric,
      passed,
      value: v,
      sector_percentile: typeof v === "number" ? Math.round(r() * 1000) / 1000 : null,
    });
  };
  (screen.filters?.children ?? []).forEach((n, i) => walk(n, ["filters", "children", i]));
  return out;
}

/** The row's own reason for a null metric (CONTRACT #18 NearMiss.note), or the mock's MISSING_INPUT. */
function missingNote(row: MockRow, metric: string): S["CellNote"] {
  return row.notes[metric] ?? SYNTHETIC_MISSING(metric);
}

function firstCondition(node: Condition | Group): Condition | null {
  if (!isGroup(node)) return node;
  for (const ch of node.children ?? []) {
    const c = firstCondition(ch);
    if (c) return c;
  }
  return null;
}

/** Histogram of the synthetic sample: 24 bins between the 2nd and 98th percentile. */
export function mockDistribution(
  data: MockData,
  metric: string,
  within: S["Within"],
  sector: S["Sector"] | null,
): S["DistributionResponse"] {
  const rows = within === "sector" && sector ? data.rows.filter((row) => row.sector === sector) : data.rows;
  const vals = rows.map((row) => row.values[metric]).filter((v): v is number => typeof v === "number");
  vals.sort((a, b) => a - b);
  const q = (p: number) => vals[Math.min(vals.length - 1, Math.max(0, Math.floor(p * (vals.length - 1))))] ?? 0;
  const lo = q(0.02);
  const hi = q(0.98);
  const nBins = 24;
  const width = (hi - lo) / nBins || 1;
  const bins = Array.from({ length: nBins }, (_, i) => ({ lo: lo + i * width, hi: lo + (i + 1) * width, count: 0 }));
  for (const v of vals) {
    const i = Math.min(nBins - 1, Math.max(0, Math.floor((v - lo) / width)));
    (bins[i] as S["HistogramBin"]).count++;
  }
  return {
    build_id: data.meta.build_id,
    metric,
    within,
    sector,
    count: vals.length,
    null_count: rows.length - vals.length,
    bins,
    percentiles: { p5: q(0.05), p25: q(0.25), p50: q(0.5), p75: q(0.75), p95: q(0.95) },
  };
}

export function mockSectors(data: MockData): S["SectorsResponse"] {
  const counts = new Map<S["Sector"], number>();
  for (const row of data.rows) counts.set(row.sector, (counts.get(row.sector) ?? 0) + 1);
  return {
    build_id: data.meta.build_id,
    sectors: [...counts].map(([sector, count]) => ({ sector, count })).sort((a, b) => b.count - a.count),
  };
}

export function mockSearch(data: MockData, q: string): S["SearchResponse"] {
  const needle = q.trim().toUpperCase();
  const results: S["SearchHit"][] = [];
  for (const row of data.rows) {
    const t = row.ticker.toUpperCase();
    const n = row.name.toUpperCase();
    const match: S["MatchType"] | null =
      t === needle ? "exact" : t.startsWith(needle) ? "ticker_prefix" : n.startsWith(needle) ? "name_prefix" : n.includes(needle) ? "fuzzy" : null;
    if (!match) continue;
    const score = { exact: 1, ticker_prefix: 0.8, name_prefix: 0.6, fuzzy: 0.3 }[match];
    results.push({ cik: row.cik, ticker: row.ticker, name: row.name, exchange: null, sector: row.sector, kind: "synthetic", match, score });
  }
  results.sort((a, b) => b.score - a.score || a.ticker.localeCompare(b.ticker));
  return { build_id: data.meta.build_id, query: q, results: results.slice(0, 20) };
}

const EXCHANGES: S["Exchange"][] = ["NYSE", "Nasdaq", "NYSE American"];

const MOCK_FLAGS: S["FlagOut"][] = [
  {
    flag_id: "dilution",
    severity: "caution",
    question: "Synthetic: share count is up in a year. What's driving the dilution?",
    evidence: { share_count_change_yoy: 0.124, note: "Synthetic evidence, not from a filing." },
  },
  {
    flag_id: "heavy_sbc",
    severity: "caution",
    question: "Synthetic: stock comp is a large share of revenue. What are FCF and margins after SBC?",
    evidence: { sbc_to_revenue: 0.181, note: "Synthetic evidence, not from a filing." },
  },
  {
    flag_id: "stale_filing",
    severity: "info",
    question: "Synthetic: the latest annual report is old. Is the company late or delisting?",
    evidence: { days_since_filing: 482, note: "Synthetic evidence, not from a filing." },
  },
  {
    flag_id: "market_cap_implausible",
    severity: "info",
    question: "Synthetic: market cap is below the average day's trading. Is the share count out of date?",
    evidence: { avg_dollar_volume_recent: 4_200_000, adv_sessions: 20, market_cap_to_adv: 0.31, note: "Synthetic evidence, not from a filing." },
  },
];

// Registry ids closest to SPEC §2.9's revenue / operating margin / FCF / share count sparklines.
export const HISTORY_METRICS = ["revenue_ttm", "operating_margin", "fcf_margin", "share_count_change_yoy"] as const;

export function mockCompany(data: MockData, ticker: string, screen: Screen | null = null): S["CompanyResponse"] | null {
  const row = data.rows.find((x) => x.ticker.toUpperCase() === ticker.toUpperCase());
  if (!row) return null;
  const r = rng(hashString(row.cik));
  const metrics: S["CompanyResponse"]["metrics"] = {};
  for (const def of data.metrics) {
    metrics[def.id] = { value: row.values[def.id] ?? null, note: row.notes[def.id] ?? (def.id in row.values ? null : SYNTHETIC_MISSING(def.id)) };
  }
  const flags = MOCK_FLAGS.filter(() => r() < 0.3);
  const history = Object.fromEntries(HISTORY_METRICS.map((m) => [m, mockHistoryPoints(row, m)]));
  return {
    build_id: data.meta.build_id,
    company: {
      cik: row.cik,
      name: row.name,
      tickers: [row.ticker],
      primary_ticker: row.ticker,
      exchange: pick(r, EXCHANGES),
      sector: row.sector,
      sic: null,
      sic_description: `Synthetic ${row.sector}`,
      kind: "synthetic",
      is_foreign_filer: false,
      is_reit: row.sector === "Real Estate",
      has_facts: true,
      filer_category: "Synthetic filer",
      fiscal_year_end: "1231",
      reporting_currency: "USD",
      last_annual_date: "2025-02-15",
      last_quarterly_date: "2025-11-05",
    },
    as_of: data.meta.as_of,
    metrics,
    flags,
    history,
    // Accession numbers are deliberately fake and link nowhere real.
    sources: [
      { accn: "0009999999-25-000001", form: "10-Q", filed: "2025-11-05", url: "#synthetic-filing" },
      { accn: "0009999999-25-000000", form: "10-K", filed: "2025-02-15", url: "#synthetic-filing" },
      { accn: "0009999999-24-000007", form: null, filed: "2024-08-07", url: "#synthetic-filing" },
    ],
    why_passed: screen ? mockWhyPassed(row, screen, rng(hashString(row.cik + JSON.stringify(screen.filters)))) : null,
  };
}

/** 10 FY points and 12 TTM points, a seeded random walk. Synthetic, like everything here. */
export function mockHistoryPoints(row: MockRow, metric: string): S["HistoryPoint"][] {
  const r = rng(hashString(row.cik + metric));
  const isFrac = metric !== "revenue_ttm";
  const current = row.values[metric];
  const anchor = typeof current === "number" ? current : isFrac ? 0.1 : 1e9;
  const step = () => (isFrac ? anchor + (r() - 0.5) * 0.08 : anchor * (0.6 + r() * 0.5));
  const round = (v: number) => (isFrac ? Math.round(v * 1e4) / 1e4 : Math.round(v));
  const points: S["HistoryPoint"][] = [];
  for (let y = 2015; y <= 2024; y++) {
    points.push({ basis: "fy", period_end: `${y}-12-31`, value: r() < 0.05 ? null : round(step()) });
  }
  const QUARTER_ENDS = ["03-31", "06-30", "09-30", "12-31"];
  for (let q = 0; q < 12; q++) {
    points.push({ basis: "ttm", period_end: `${2023 + Math.floor(q / 4)}-${QUARTER_ENDS[q % 4]}`, value: round(step()) });
  }
  return points;
}

/** CSV for /api/screen/export: visible columns + as-of stamps + null-reason notes (SPEC §2.12). */
export function mockCsv(res: S["ScreenResponse"], screen: Screen): string {
  const cols = responseColumns(screen);
  const esc = (s: string) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
  const header = [...cols, "as_of_fundamentals", "as_of_prices", "notes"];
  const lines = res.results.map((row) => {
    const notes = Object.entries(row.notes)
      .map(([k, n]) => `${k}: ${n.code}`)
      .join("; ");
    return [
      ...cols.map((c) => (row.values[c] === null || row.values[c] === undefined ? "" : String(row.values[c]))),
      res.as_of.fundamentals ?? "",
      res.as_of.prices ?? "",
      notes,
    ]
      .map((x) => esc(String(x)))
      .join(",");
  });
  return [header.join(","), ...lines].join("\n") + "\n";
}
