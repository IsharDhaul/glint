// The screen engine (engine/glint/screen/compile.py + engine.py), re-done in TypeScript over the
// mock's synthetic companies, so mock mode filters for real: the sieve counts, results, near
// misses, ranks and why-it-passed all come from evaluating the screen, never from sampling.
//
// Mirrors the engine's rules:
// - universe: exchange, kinds, sectors, foreign/stale/no-facts, and numeric bounds a null never meets;
// - stats over the universe: percent_rank() per scope (null for nulls and small sectors), sector
//   medians (null for small sectors), peer counts;
// - a leaf compares a raw value, a percentile, or a gap/ratio to the sector median, with
//   `float_tolerance`; `missing` decides nulls; `opt` is "would pass if every null passed";
// - funnel steps are sequential; near misses fail exactly one top-level step;
// - distance = |x − t| / |t| (|x − t| when t = 0), or the percentile gap.

import type { components } from "@/lib/api/types";
import { effectiveUniverse } from "@/lib/screen/defaults";
import { describeCondition, describeNode, metricMap } from "@/lib/screen/describe";
import { isGroup, type Condition, type Group, type MetricDefinition, type Screen } from "@/lib/screen/types";

type S = components["schemas"];
type Row = S["ResultRow"];
type Cell = Row["values"][string];

export type Profile = {
  header: S["CompanyHeader"];
  is_stale: boolean;
  flags: S["FlagOut"][];
};

export type ScreenConfig = { float_tolerance: number; small_peer_group_min: number };

export type EvalData = {
  metrics: MetricDefinition[];
  rows: Row[];
  profiles: Record<string, Profile>;
  config: ScreenConfig;
};

/** Engine: at most this many near misses (engine/glint/screen/engine.py MAX_NEAR_MISSES). */
export const MAX_NEAR_MISSES = 25;

const CATEGORICAL = new Set(["ticker", "name", "sector", "exchange", "kind"]);
const PCT = new Set(["pct_rank_gte", "pct_rank_lte"]);
const VS = new Set(["vs_sector_median_gte", "vs_sector_median_lte"]);

const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** A company's value for a metric or categorical field (exchange and kind live on the header). */
export function fieldValue(row: Row, field: string, profile: Profile | undefined): Cell {
  if (field === "ticker" || field === "name" || field === "sector") return row[field];
  if (field === "exchange") return profile?.header.exchange ?? null;
  if (field === "kind") return profile?.header.kind ?? null;
  const v = row.values[field];
  return v === undefined ? null : v;
}

// ---- universe ----------------------------------------------------------------------------

function inUniverse(row: Row, p: Profile | undefined, u: Required<S["Universe"]>, optimistic: boolean): boolean {
  const h = p?.header;
  const exchange = h?.exchange ?? null;
  if (exchange === null ? !optimistic : !u.exchanges.includes(exchange)) return false;
  if (u.sectors_include.length > 0 && !u.sectors_include.includes(row.sector)) return false;
  if (u.sectors_exclude.includes(row.sector)) return false;
  if (h && u.exclude_kinds.includes(h.kind)) return false;
  if (!u.include_foreign_filers && h?.is_foreign_filer) return false;
  if (!u.include_stale && p?.is_stale) return false;
  if (!u.include_no_facts && !(h?.has_facts ?? false)) return false;
  const bounds: [string, "gte" | "lte", number | null][] = [
    ["market_cap", "gte", u.market_cap_min],
    ["market_cap", "lte", u.market_cap_max],
    ["avg_dollar_volume_3m", "gte", u.avg_dollar_volume_min],
    ["days_since_filing", "lte", u.max_days_since_filing],
  ];
  for (const [col, op, bound] of bounds) {
    if (bound === null) continue;
    const v = row.values[col];
    if (!num(v)) {
      if (!optimistic) return false;
      continue;
    }
    if (op === "gte" ? v < bound : v > bound) return false;
  }
  return true;
}

// ---- stats over the universe -------------------------------------------------------------

class Stats {
  private cache = new Map<string, Map<string, number | null>>();
  constructor(
    private rows: Row[],
    private config: ScreenConfig,
  ) {}

  private memo(key: string, build: () => Map<string, number | null>): Map<string, number | null> {
    let m = this.cache.get(key);
    if (!m) {
      m = build();
      this.cache.set(key, m);
    }
    return m;
  }

  /** count(x) OVER (PARTITION BY sector): non-null values in the company's sector. */
  peerCount(metric: string): Map<string, number | null> {
    return this.memo(`n:${metric}`, () => {
      const bySector = new Map<string, number>();
      for (const r of this.rows) if (num(r.values[metric])) bySector.set(r.sector, (bySector.get(r.sector) ?? 0) + 1);
      return new Map(this.rows.map((r) => [r.cik, bySector.get(r.sector) ?? 0]));
    });
  }

  smallPeer(cik: string, metric: string): boolean {
    return (this.peerCount(metric).get(cik) ?? 0) < this.config.small_peer_group_min;
  }

  /** percent_rank() over non-null values in scope: (rank − 1) / (n − 1), ties share the lowest rank. */
  percentile(metric: string, within: S["Within"], ascending = true): Map<string, number | null> {
    return this.memo(`p:${metric}:${within}:${ascending}`, () => {
      const out = new Map<string, number | null>();
      const groups = new Map<string, number[]>();
      const key = (r: Row) => (within === "sector" ? r.sector : "");
      for (const r of this.rows) {
        const v = r.values[metric];
        if (num(v)) {
          const g = groups.get(key(r));
          if (g) g.push(v);
          else groups.set(key(r), [v]);
        }
      }
      for (const vals of groups.values()) vals.sort((a, b) => (ascending ? a - b : b - a));
      for (const r of this.rows) {
        const v = r.values[metric];
        if (!num(v) || (within === "sector" && this.smallPeer(r.cik, metric))) {
          out.set(r.cik, null);
          continue;
        }
        const vals = groups.get(key(r)) ?? [];
        const below = vals.findIndex((x) => (ascending ? x >= v : x <= v));
        out.set(r.cik, vals.length > 1 ? below / (vals.length - 1) : 0);
      }
      return out;
    });
  }

  /** rank() with 1 = best over non-null values in scope (rank_sum). */
  ordinal(metric: string, within: S["Within"], higherFirst: boolean): Map<string, number | null> {
    return this.memo(`o:${metric}:${within}:${higherFirst}`, () => {
      const desc = this.percentile(metric, within, !higherFirst);
      const out = new Map<string, number | null>();
      const groups = new Map<string, number>();
      const key = (r: Row) => (within === "sector" ? r.sector : "");
      for (const r of this.rows) if (num(r.values[metric])) groups.set(key(r), (groups.get(key(r)) ?? 0) + 1);
      for (const r of this.rows) {
        const p = desc.get(r.cik);
        const n = groups.get(key(r)) ?? 0;
        out.set(r.cik, p === null || p === undefined ? null : Math.round(p * (n - 1)) + 1);
      }
      return out;
    });
  }

  /** Sector median over the universe (interpolated, like DuckDB's median); null for small sectors. */
  sectorMedian(metric: string): Map<string, number | null> {
    return this.memo(`m:${metric}`, () => {
      const groups = new Map<string, number[]>();
      for (const r of this.rows) {
        const v = r.values[metric];
        if (num(v)) {
          const g = groups.get(r.sector);
          if (g) g.push(v);
          else groups.set(r.sector, [v]);
        }
      }
      const med = new Map<string, number>();
      for (const [sector, vals] of groups) {
        vals.sort((a, b) => a - b);
        const mid = (vals.length - 1) / 2;
        med.set(sector, ((vals[Math.floor(mid)] as number) + (vals[Math.ceil(mid)] as number)) / 2);
      }
      return new Map(this.rows.map((r) => [r.cik, this.smallPeer(r.cik, metric) ? null : (med.get(r.sector) ?? null)]));
    });
  }
}

// ---- leaves --------------------------------------------------------------------------------

export type LeafResult = {
  cond: Condition;
  path: (string | number)[];
  /** The value compared: raw, a percentile, or the gap/ratio to the sector median. */
  v: Cell;
  /** vs-median only: the raw value the median implies. */
  t: number | null;
  ok: boolean;
  opt: boolean;
  d: number | null;
};

function unitOf(metric: string, defs: Map<string, MetricDefinition>): S["Unit"] {
  return defs.get(metric)?.unit ?? (CATEGORICAL.has(metric) ? "text" : "score");
}

function evalLeaf(
  cond: Condition,
  path: (string | number)[],
  row: Row,
  profile: Profile | undefined,
  stats: Stats,
  defs: Map<string, MetricDefinition>,
  tol: number,
): LeafResult {
  const raw = fieldValue(row, cond.metric, profile);
  let v: Cell = raw;
  let t: number | null = null;
  if (PCT.has(cond.cmp)) {
    v = stats.percentile(cond.metric, cond.within ?? "universe").get(row.cik) ?? null;
  } else if (VS.has(cond.cmp)) {
    const med = stats.sectorMedian(cond.metric).get(row.cik) ?? null;
    const k = cond.value as number;
    const unit = unitOf(cond.metric, defs);
    if (unit === "frac" || unit === "pp") {
      v = num(raw) && med !== null ? raw - med : null;
      t = med === null ? null : med + k;
    } else {
      // A ratio to a median ≤ 0 has no meaning: it reads as missing.
      v = num(raw) && med !== null && med > 0 ? raw / med : null;
      t = med !== null && med > 0 ? med * k : null;
    }
  }

  const test = (x: Cell): boolean => {
    const c = cond.value;
    switch (cond.cmp) {
      case "gt":
        return num(x) && x > (c as number) + tol;
      case "gte":
      case "pct_rank_gte":
      case "vs_sector_median_gte":
        return num(x) && x >= (c as number) - tol;
      case "lt":
        return num(x) && x < (c as number) - tol;
      case "lte":
      case "pct_rank_lte":
      case "vs_sector_median_lte":
        return num(x) && x <= (c as number) + tol;
      case "between": {
        const [lo, hi] = c as [number, number];
        return num(x) && x >= lo - tol && x <= hi + tol;
      }
      case "eq":
        return x === c;
      case "neq":
        return x !== c;
      case "in":
        return Array.isArray(c) && (c as Cell[]).includes(x);
      case "is_null":
        return x === null;
      case "not_null":
        return x !== null;
    }
  };

  let ok: boolean;
  let opt: boolean;
  if (cond.cmp === "is_null" || cond.cmp === "not_null") {
    ok = test(v);
    // `not_null` removes a company only for missing data; `is_null` removes companies with data.
    opt = cond.cmp === "not_null" ? true : ok;
  } else if (v === null) {
    ok = cond.missing === "pass";
    opt = true;
  } else {
    ok = test(v);
    opt = ok;
  }
  return { cond, path, v, t, ok, opt, d: distance(cond, raw, v, t) };
}

/** engine leaf_distance_sql: relative gap to the threshold, or the plain percentile gap. */
function distance(cond: Condition, raw: Cell, v: Cell, t: number | null): number | null {
  const rel = (x: number, at: number) => Math.abs(x - at) / (Math.abs(at) || 1);
  if (PCT.has(cond.cmp)) return num(v) && num(cond.value) ? Math.abs(v - cond.value) : null;
  if (VS.has(cond.cmp)) return num(raw) && t !== null ? rel(raw, t) : null;
  if (cond.cmp === "between" && Array.isArray(cond.value) && num(raw)) {
    const [lo, hi] = cond.value as [number, number];
    return rel(raw, raw < lo ? lo : hi);
  }
  if (["gt", "gte", "lt", "lte"].includes(cond.cmp) && num(raw) && num(cond.value)) return rel(raw, cond.value);
  return null;
}

// ---- nodes ----------------------------------------------------------------------------------

type NodeResult = { ok: boolean; opt: boolean; leaves: LeafResult[]; children: NodeResult[] | null; node: Condition | Group };

function evalNode(node: Condition | Group, path: (string | number)[], ...rest: [Row, Profile | undefined, Stats, Map<string, MetricDefinition>, number]): NodeResult {
  if (!isGroup(node)) {
    const leaf = evalLeaf(node, path, ...rest);
    return { ok: leaf.ok, opt: leaf.opt, leaves: [leaf], children: null, node };
  }
  const children = (node.children ?? []).map((ch, j) => evalNode(ch, [...path, "children", j], ...rest));
  const and = node.op === "and";
  const fold = (k: "ok" | "opt") => (and ? children.every((c) => c[k]) : children.some((c) => c[k]));
  return { ok: fold("ok"), opt: fold("opt"), leaves: children.flatMap((c) => c.leaves), children, node };
}

/** engine _explain_failure: OR → closest failing child; AND → the furthest (unknown = furthest). */
function explainFailure(n: NodeResult): LeafResult {
  if (n.children === null) return n.leaves[0] as LeafResult;
  const failing = n.children.filter((c) => !c.ok).map(explainFailure);
  if (isGroup(n.node) && n.node.op === "or") {
    const known = failing.filter((lf) => lf.d !== null);
    return known.length > 0 ? known.reduce((a, b) => ((b.d ?? 0) < (a.d ?? 0) ? b : a)) : (failing[0] as LeafResult);
  }
  const unknown = failing.find((lf) => lf.d === null);
  return unknown ?? failing.reduce((a, b) => ((b.d ?? 0) > (a.d ?? 0) ? b : a));
}

// ---- the screen ---------------------------------------------------------------------------

export type Evaluated = {
  total: number;
  universe: Row[];
  universeIfNullsPassed: number;
  /** Per universe row, per top-level step. */
  steps: Map<string, NodeResult[]>;
  stats: Stats;
};

export function evaluate(data: EvalData, screen: Screen): Evaluated {
  const u = effectiveUniverse(screen.universe);
  const defs = metricMap(data.metrics);
  const universe = data.rows.filter((r) => inUniverse(r, data.profiles[r.cik], u, false));
  const universeIfNullsPassed = data.rows.filter((r) => inUniverse(r, data.profiles[r.cik], u, true)).length;
  const stats = new Stats(universe, data.config);
  const top = screen.filters?.children ?? [];
  const steps = new Map<string, NodeResult[]>();
  for (const row of universe) {
    steps.set(
      row.cik,
      top.map((node, i) => evalNode(node, ["filters", "children", i], row, data.profiles[row.cik], stats, defs, data.config.float_tolerance)),
    );
  }
  return { total: data.rows.length, universe, universeIfNullsPassed, steps, stats };
}

export function funnelOf(ev: Evaluated, screen: Screen, defs: Map<string, MetricDefinition>): S["FunnelStep"][] {
  const steps: S["FunnelStep"][] = [
    {
      index: 0,
      label: "Universe",
      filter_path: null,
      remaining: ev.universe.length,
      removed: ev.total - ev.universe.length,
      removed_missing: ev.universeIfNullsPassed - ev.universe.length,
      binding: false,
    },
  ];
  let alive = ev.universe;
  (screen.filters?.children ?? []).forEach((node, k) => {
    const res = (r: Row) => (ev.steps.get(r.cik) as NodeResult[])[k] as NodeResult;
    const kept = alive.filter((r) => res(r).ok);
    steps.push({
      index: k + 1,
      label: describeNode(node, defs),
      filter_path: ["filters", "children", k],
      remaining: kept.length,
      removed: alive.length - kept.length,
      removed_missing: alive.filter((r) => !res(r).ok && res(r).opt).length,
      binding: false,
    });
    alive = kept;
  });
  const filterSteps = steps.slice(1);
  const top = Math.max(0, ...filterSteps.map((s) => s.removed));
  const first = filterSteps.find((s) => s.removed === top);
  if (first && top > 0) first.binding = true;
  return steps;
}

export function passing(ev: Evaluated): Row[] {
  return ev.universe.filter((r) => (ev.steps.get(r.cik) ?? []).every((s) => s.ok));
}

export function nearMisses(ev: Evaluated, data: EvalData, defs: Map<string, MetricDefinition>): S["NearMiss"][] {
  const out: S["NearMiss"][] = [];
  for (const row of ev.universe) {
    const results = ev.steps.get(row.cik) ?? [];
    const failed = results.map((r, i) => [r, i] as const).filter(([r]) => !r.ok);
    if (failed.length !== 1) continue;
    const [step, i] = failed[0] as readonly [NodeResult, number];
    const leaf = explainFailure(step);
    const { cond } = leaf;
    const raw = fieldValue(row, cond.metric, data.profiles[row.cik]);
    const value = PCT.has(cond.cmp) ? leaf.v : raw;
    const threshold = VS.has(cond.cmp) ? leaf.t : ((cond.value ?? null) as S["NearMiss"]["threshold"]);
    out.push({
      cik: row.cik,
      ticker: row.ticker,
      name: row.name,
      sector: row.sector,
      failed_filter_path: ["filters", "children", i],
      failed_label: describeNode(step.node, defs),
      metric: cond.metric,
      cmp: cond.cmp,
      value,
      threshold,
      distance: leaf.d,
      note: leaf.v === null ? nearMissNote(leaf, row, ev.stats, data.config) : null,
    });
  }
  out.sort((a, b) => Number(a.distance === null) - Number(b.distance === null) || (a.distance ?? 0) - (b.distance ?? 0) || (a.ticker < b.ticker ? -1 : a.ticker > b.ticker ? 1 : 0));
  return out.slice(0, MAX_NEAR_MISSES);
}

/** engine _near_miss_note: the metric's own reason, a small sector, or a median ≤ 0. */
function nearMissNote(leaf: LeafResult, row: Row, stats: Stats, config: ScreenConfig): S["CellNote"] {
  const metric = leaf.cond.metric;
  if (row.values[metric] === null || row.values[metric] === undefined) {
    return row.notes[metric] ?? { code: "MISSING_INPUT", message: `${metric} is missing; no reason recorded.` };
  }
  if (stats.smallPeer(row.cik, metric)) {
    return { code: "SMALL_PEER_GROUP", message: `Fewer than ${config.small_peer_group_min} ${metric} values in ${row.sector}: no sector percentile or median.` };
  }
  return { code: "NEGATIVE_DENOMINATOR", message: `${row.sector} median ${metric} is ≤ 0: a ratio to it isn't meaningful.` };
}

// ---- ranking -------------------------------------------------------------------------------

export type Score = { score: number | null; contributions: Record<string, number | null>; note: S["CellNote"] | null };

export function scores(ev: Evaluated, screen: Screen, rows: Row[], data: EvalData): Map<string, Score> {
  const out = new Map<string, Score>();
  const rank = screen.rank;
  if (!rank || rank.factors.length === 0) return out;
  const defs = metricMap(data.metrics);
  const method = rank.method ?? "percentile_composite";
  const within = rank.within ?? "universe";
  const required = method === "rank_sum" ? 1 : (rank.min_factor_coverage ?? 0.7);
  const tol = data.config.float_tolerance;
  const totalW = rank.factors.reduce((s, f) => s + f.weight, 0);
  for (const row of rows) {
    const raw: Record<string, number | null> = {};
    for (const f of rank.factors) {
      const higher = defs.get(f.metric)?.better === "higher";
      const col = method === "percentile_composite" ? ev.stats.percentile(f.metric, within, higher) : ev.stats.ordinal(f.metric, within, higher);
      raw[f.metric] = col.get(row.cik) ?? null;
    }
    const present = rank.factors.filter((f) => raw[f.metric] !== null);
    const presentW = present.reduce((s, f) => s + f.weight, 0);
    const contributions: Record<string, number | null> = Object.fromEntries(rank.factors.map((f) => [f.metric, null]));
    if (presentW / totalW < required - tol) {
      const missing = rank.factors.filter((f) => raw[f.metric] === null).map((f) => f.metric);
      const small = missing.some((m) => ev.stats.smallPeer(row.cik, m));
      const reason = small ? "fewer than the minimum peers in its sector" : "missing";
      out.set(row.cik, {
        score: null,
        contributions,
        note: {
          code: small ? "SMALL_PEER_GROUP" : "MISSING_INPUT",
          message: `Factor coverage ${Math.round((presentW / totalW) * 100)}% < ${Math.round(required * 100)}%: ${missing.join(", ")} ${reason}.`,
        },
      });
      continue;
    }
    const meanW = totalW / rank.factors.length;
    for (const f of present) {
      contributions[f.metric] = method === "percentile_composite" ? (f.weight / presentW) * (raw[f.metric] as number) : (f.weight / meanW) * (raw[f.metric] as number);
    }
    const score = Object.values(contributions).reduce<number>((s, c) => s + (c ?? 0), 0);
    out.set(row.cik, { score, contributions, note: null });
  }
  return out;
}

// ---- why it passed -------------------------------------------------------------------------

/** api/why.py: the universe outcome, then one outcome per filter leaf (depth-first). */
export function whyPassed(data: EvalData, screen: Screen, cik: string): S["FilterOutcome"][] {
  const ev = evaluate(data, screen);
  const row = ev.universe.find((r) => r.cik === cik);
  const out: S["FilterOutcome"][] = [{ filter_path: ["universe"], label: "Universe", passed: row !== undefined, value: null, sector_percentile: null }];
  if (!row) return out; // outside the screen's universe, its filters aren't evaluated
  const defs = metricMap(data.metrics);
  for (const step of ev.steps.get(cik) ?? []) {
    for (const leaf of step.leaves) {
      const metric = leaf.cond.metric;
      const unit = defs.get(metric)?.unit;
      const numeric = !CATEGORICAL.has(metric) && unit !== undefined && unit !== "bool";
      out.push({
        filter_path: leaf.path,
        label: describeCondition(leaf.cond, defs),
        passed: leaf.ok,
        value: fieldValue(row, metric, data.profiles[cik]),
        sector_percentile: numeric ? (ev.stats.percentile(metric, "sector").get(cik) ?? null) : null,
      });
    }
  }
  return out;
}
