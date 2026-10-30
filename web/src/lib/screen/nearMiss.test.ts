import { describe, expect, it } from "vitest";
import { metricMap } from "./describe";
import { countByFilter, describeDistance, describeThreshold, nearMissNote, nearMissUnit } from "./nearMiss";
import type { MetricDefinition, NearMiss } from "./types";

const d = (id: string, unit: MetricDefinition["unit"]): MetricDefinition => ({
  id,
  name: id,
  category: "profitability",
  unit,
  better: "higher",
  tier: "sec",
  priority: "P0",
  basis: "ttm",
  definition: "",
  inputs: [],
  status: "live",
});
const metrics = metricMap([d("roic", "frac"), d("pe_ttm", "x"), d("market_cap", "usd")]);

const nm = (p: Partial<NearMiss>): NearMiss => ({
  cik: "1",
  ticker: "SYN1",
  name: "Synthetic 1",
  sector: "Technology",
  failed_filter_path: ["filters", "children", 0],
  failed_label: "x",
  metric: "roic",
  cmp: "gte",
  value: 0.146,
  threshold: 0.15,
  distance: 0.0267,
  ...p,
});

describe("near-miss display", () => {
  it("plain thresholds use the metric's unit", () => {
    expect(describeThreshold(nm({}), metrics)).toBe("≥ 15.0%");
    expect(describeThreshold(nm({ metric: "pe_ttm", cmp: "between", threshold: [8, 20], value: 21 }), metrics)).toBe("between 8.0x and 20.0x");
  });

  it("percentile filters are fractions of the ranking, gaps in points", () => {
    const p = nm({ cmp: "pct_rank_gte", value: 0.67, threshold: 0.7, distance: 0.03 });
    expect(nearMissUnit(p, metrics)).toBe("frac");
    expect(describeThreshold(p, metrics)).toBe("percentile ≥ 70.0%");
    expect(describeDistance(p)).toBe("3.0 pts away");
  });

  it("vs-median shows the raw threshold the median implies", () => {
    expect(describeThreshold(nm({ metric: "market_cap", cmp: "vs_sector_median_gte", threshold: 1.2e9 }), metrics)).toBe(
      "≥ $1.20B (implied by the sector median)",
    );
  });

  it("relative distance, and none when the API has none", () => {
    expect(describeDistance(nm({}))).toBe("2.7% away");
    expect(describeDistance(nm({ distance: null }))).toBeNull();
  });

  it("reads a note when the contract carries one", () => {
    expect(nearMissNote(nm({}))).toBeNull();
    expect(nearMissNote({ ...nm({ value: null }), note: { code: "SMALL_PEER_GROUP", message: "x" } } as NearMiss)?.code).toBe("SMALL_PEER_GROUP");
  });

  it("counts by failed filter in first-seen order", () => {
    const a = ["filters", "children", 0];
    const b = ["filters", "children", 2];
    expect(countByFilter([nm({ failed_filter_path: b }), nm({ failed_filter_path: a }), nm({ failed_filter_path: b })])).toEqual([
      { key: "filters.children.2", path: b, count: 2 },
      { key: "filters.children.0", path: a, count: 1 },
    ]);
  });
});
