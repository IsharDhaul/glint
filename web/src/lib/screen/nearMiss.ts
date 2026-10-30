import { formatMetric, formatValue, type Unit } from "@/lib/format";
import { CMP_LABEL } from "./filters";
import type { CellNote } from "@/lib/notes";
import type { MetricDefinition, NearMiss } from "./types";

// Display rules for near misses, following the engine (WT-04 decisions):
// - metric/cmp/value/threshold describe the *explaining leaf* (an OR group's closest child);
// - percentile filters report the company's percentile against the percentile threshold;
// - vs-median filters report the raw value against the raw value the median implies;
// - distance = |x − t| / |t| (or the plain percentile gap), null when there's no distance.

const PCT = new Set(["pct_rank_gte", "pct_rank_lte"]);
const VS = new Set(["vs_sector_median_gte", "vs_sector_median_lte"]);

/** Unit `value` and `threshold` are in: percentiles are fractions; everything else the metric's. */
export function nearMissUnit(m: NearMiss, metrics: Map<string, MetricDefinition>): Unit {
  if (PCT.has(m.cmp)) return "frac";
  return metrics.get(m.metric)?.unit ?? "text";
}

/** The comparison as shown: "≥ 15.0%", "between 8.0x and 20.0x", "percentile ≥ 70.0%", "≥ $1.20B (sector median)". */
export function describeThreshold(m: NearMiss, metrics: Map<string, MetricDefinition>): string {
  const unit = nearMissUnit(m, metrics);
  const def = { id: PCT.has(m.cmp) ? "" : m.metric, unit };
  const one = (v: unknown) => (v === null || v === undefined ? "—" : formatMetric(def, v as number | string | boolean));
  const t = m.threshold;
  if (m.cmp === "between" && Array.isArray(t)) return `between ${one(t[0])} and ${one(t[1])}`;
  if (m.cmp === "in" && Array.isArray(t)) return `in ${t.map(one).join(", ")}`;
  if (VS.has(m.cmp)) return `${m.cmp.endsWith("gte") ? "≥" : "≤"} ${one(t)} (implied by the sector median)`;
  if (m.cmp === "is_null" || m.cmp === "not_null") return CMP_LABEL[m.cmp];
  return `${CMP_LABEL[m.cmp]} ${Array.isArray(t) ? t.map(one).join(", ") : one(t)}`;
}

/** "4.0% away" (relative gap) or "3.0 pts away" for percentile gaps; null without a distance. */
export function describeDistance(m: NearMiss): string | null {
  if (m.distance === null || !Number.isFinite(m.distance)) return null;
  if (PCT.has(m.cmp)) return `${formatValue("pp", m.distance).replace(/^\+/, "").replace(" pp", " pts")} away`;
  return `${formatValue("frac", m.distance)} away`;
}

/**
 * The reason for a null near-miss value. `NearMiss` has no notes field yet (WT-04's proposed
 * `note`, §8.6); when the contract adds it this picks it up, until then it says so plainly.
 */
export function nearMissNote(m: NearMiss): CellNote | null {
  const note = (m as NearMiss & { note?: CellNote | null }).note;
  return note ?? null;
}

/** Counts per failed filter, in first-seen order, for the panel's filter chips. */
export function countByFilter(items: NearMiss[]): { key: string; path: (string | number)[]; count: number }[] {
  const out = new Map<string, { key: string; path: (string | number)[]; count: number }>();
  for (const m of items) {
    const key = m.failed_filter_path.join(".");
    const cur = out.get(key);
    if (cur) cur.count++;
    else out.set(key, { key, path: m.failed_filter_path, count: 1 });
  }
  return [...out.values()];
}
