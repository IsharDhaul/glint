import { describe, expect, it } from "vitest";
import { evidenceLabel, formatEvidence, series, sourceHref } from "./company";
import { formatValue } from "./format";
import { metricMap } from "./screen/describe";
import type { MetricDefinition } from "./screen/types";

const metrics = metricMap([
  { id: "share_count_change_yoy", name: "Share count change (YoY)", category: "quality", unit: "frac", better: "lower", tier: "sec", priority: "P0", basis: "ttm", definition: "", inputs: [], status: "live" },
] satisfies MetricDefinition[]);

describe("flag evidence", () => {
  it("formats registry metrics with their unit and other values plainly", () => {
    expect(formatEvidence("share_count_change_yoy", 0.124, metrics)).toBe("12.4%");
    expect(formatEvidence("days", 482, metrics)).toBe("482");
    expect(formatEvidence("ratio", 1.234, metrics)).toBe("1.23");
    expect(formatEvidence("late", true, metrics)).toBe("Yes");
    expect(formatEvidence("form", "NT 10-K", metrics)).toBe("NT 10-K");
    expect(formatEvidence("x", null, metrics)).toBe("—");
  });

  it("formats market_cap_implausible's non-metric evidence with its unit", () => {
    expect(formatEvidence("avg_dollar_volume_recent", 4_000_000, metrics)).toBe(formatValue("usd", 4_000_000));
    expect(formatEvidence("market_cap_to_adv", 0.25, metrics)).toBe("25.0%");
    expect(formatEvidence("adv_sessions", 20, metrics)).toBe("20");
  });

  it("labels keys by metric name when known", () => {
    expect(evidenceLabel("share_count_change_yoy", metrics)).toBe("Share count change (YoY)");
    expect(evidenceLabel("prior_fy_end", metrics)).toBe("prior fy end");
  });

  // Every non-metric key the engine's flags write (engine/glint/flags/engine.py), as found on a
  // real build (WT-52): a name in words and a value in its unit, never "dso change yoy 43.22".
  it("names and formats every flag's own evidence keys", () => {
    expect(evidenceLabel("dso_change_yoy", metrics)).toBe("Days sales outstanding, change in a year");
    expect(formatEvidence("dso_change_yoy", 0.4322, metrics)).toBe("43.2%");
    expect(formatEvidence("inventory_minus_revenue_growth", 0.25, metrics)).toBe("+25.0 pp");
    expect(evidenceLabel("cfo_fy0", metrics)).toBe("Operating cash flow, latest fiscal year");
    expect(formatEvidence("cfo_fy1", -2_500_000, metrics, "USD")).toBe("−$2.50M");
    expect(evidenceLabel("equity_mrq", metrics)).toBe("Shareholders' equity, latest quarter");
    expect(evidenceLabel("market_cap_to_adv", metrics)).toBe("Market cap as a share of a day's dollar volume");
    expect(evidenceLabel("adv_sessions", metrics)).toBe("Sessions in that average");
    expect(formatEvidence("change", -0.31, metrics)).toBe("−31.0%");
    expect(evidenceLabel("value", metrics)).toBe("Value as filed now");
    expect(evidenceLabel("first_filed_value", metrics)).toBe("Value as first filed");
  });

  // Filed amounts are in the reporting currency: a TWD filer's equity never shows a "$".
  it("formats filed amounts in the company's reporting currency", () => {
    expect(formatEvidence("equity_mrq", 3_900_000_000_000, metrics, "TWD")).toBe("3.90T TWD");
    expect(formatEvidence("first_filed_value", 1_200_000, metrics, "EUR")).toBe("1.20M EUR");
    expect(formatEvidence("value", -5_000, metrics, "USD")).toBe("−$5.00K");
    expect(formatEvidence("net_income_fy0", 1e9, metrics, null)).toBe("1.00B (currency not stated)");
    expect(formatEvidence("avg_dollar_volume_recent", 4_000_000, metrics, "TWD")).toBe(formatValue("usd", 4_000_000));
  });
});

describe("sources", () => {
  it("links only to EDGAR archives", () => {
    expect(sourceHref("https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/")).toMatch(/^https:\/\/www\.sec\.gov/);
    expect(sourceHref("#synthetic-filing")).toBeNull();
    expect(sourceHref("http://www.sec.gov/Archives/edgar/data/1/2/")).toBeNull();
    expect(sourceHref("https://evil.example/Archives/edgar/data/1/")).toBeNull();
  });
});

describe("history series", () => {
  it("splits by basis, oldest first", () => {
    const pts = [
      { basis: "fy" as const, period_end: "2024-12-31", value: 2 },
      { basis: "ttm" as const, period_end: "2025-06-30", value: 9 },
      { basis: "fy" as const, period_end: "2023-12-31", value: 1 },
    ];
    expect(series(pts, "fy").map((p) => p.value)).toEqual([1, 2]);
    expect(series(pts, "ttm")).toHaveLength(1);
    expect(series(undefined, "fy")).toEqual([]);
  });
});
