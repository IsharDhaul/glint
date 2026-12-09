import { describe, expect, it } from "vitest";
import type { MetricDefinition, Screen } from "@/lib/screen/types";
import { figuresFor, inputLines, inputValue, type MetricInput, type SourceFiling } from "./inputs";

// Inputs in the route's shape, copied from `GET /api/companies/AAPL/metrics/{id}/explain` on build
// 20261209T154435Z (fcf_yield and roic), trimmed to one of each kind.
const base = { unit: "USD", line_item: null, basis: null, period_start: null, period_end: null, tag: null, accession: null, derived: false, ticker: null, metric_id: null, note: null } as const;
const tagged: MetricInput = {
  ...base,
  label: "operating_income_ttm",
  source: "filing",
  value: 158063000000,
  line_item: "operating_income",
  basis: "ttm",
  period_start: "2025-09-28",
  period_end: "2026-09-26",
  tag: "OperatingIncomeLoss",
  accession: "0000320193-26-000026",
};
const derived: MetricInput = { ...base, label: "total_debt_mrq", source: "filing", value: 81567000000, line_item: "total_debt", basis: "mrq", period_end: "2026-09-26", accession: "0000320193-26-000026", derived: true };
const missing: MetricInput = { ...base, label: "minority_interest_mrq", source: "filing", value: null, unit: null, line_item: "minority_interest", basis: "mrq", period_end: "2026-09-26" };
const metric: MetricInput = { ...base, label: "market_cap (metric)", source: "metric", value: 5145119037100, unit: "usd", metric_id: "market_cap" };
const price: MetricInput = { ...base, label: "close", source: "price", value: 211.5, unit: null, period_end: "2026-12-08", ticker: "AAPL" };

const sources: SourceFiling[] = [
  { accn: "0000320193-26-000026", form: "10-K", filed: "2026-11-03", url: "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/" },
  { accn: "0009999999-26-100001", form: "10-Q", filed: "2026-08-01", url: "#synthetic-filing" },
];
const defs = new Map([["market_cap", { id: "market_cap", name: "Market cap", unit: "usd" } as MetricDefinition]]);

describe("a metric's inputs in words", () => {
  it("a tagged filing input: line item, dollars, TTM period, tag and an EDGAR link from the company's sources", () => {
    expect(inputLines([tagged], defs, sources)[0]).toEqual({
      label: "operating_income",
      value: "$158B",
      period: "TTM, 2025-09-28 to 2026-09-26",
      source: "XBRL tag, 10-K",
      tag: "OperatingIncomeLoss",
      accession: "0000320193-26-000026",
      href: "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/",
      derived: false,
      note: null,
    });
  });

  it("a derived instant says so and has no tag", () => {
    const [l] = inputLines([derived], defs, sources);
    expect(l).toMatchObject({ period: "MRQ, at 2026-09-26", source: "Built from other line items, 10-K", tag: null, derived: true });
  });

  it("a missing input keeps a null value (the drawer shows the note)", () => {
    const [l] = inputLines([missing], defs, sources);
    expect(l).toMatchObject({ label: "minority_interest", value: null, accession: null, href: null, source: "Summed from quarters" });
  });

  it("a metric input reads in that metric's unit; a price input is a close", () => {
    const [m, p] = inputLines([metric, price], defs, sources);
    expect(m).toMatchObject({ label: "market_cap (metric)", value: "$5.15T", source: "The metric Market cap", period: null });
    expect(p).toMatchObject({ value: "$211.50", period: "Close on 2026-12-08", source: "AAPL's close (market price)" });
  });

  it("links only real EDGAR URLs; an accession the sources don't list stays plain", () => {
    expect(inputLines([{ ...tagged, accession: "0009999999-26-100001" }], defs, sources)[0]).toMatchObject({ href: null, source: "XBRL tag, 10-Q" });
    expect(inputLines([{ ...tagged, accession: "0000000000-00-000000" }], defs, sources)[0]).toMatchObject({ href: null, source: "XBRL tag" });
  });
});

describe("input values", () => {
  it("another currency keeps its code; an unknown unit gets two decimals and its name", () => {
    expect(inputValue({ ...tagged, unit: "CNY", value: 1.24e9 }, defs)).toBe("1.24B CNY");
    expect(inputValue({ ...tagged, unit: "EUR/shares", value: -2.5 }, defs)).toBe("−2.50 EUR a share");
    expect(inputValue({ ...tagged, unit: "USD/shares", value: 6.11 }, defs)).toBe("$6.11 a share");
    expect(inputValue({ ...tagged, unit: "shares", value: 14840000000 }, defs)).toBe("14,840,000,000 shares");
    expect(inputValue({ ...tagged, unit: "pure", value: 0.2101 }, defs)).toBe("0.21 pure");
    expect(inputValue({ ...tagged, unit: null, value: -0.001 }, defs)).toBe("0.00");
  });
});

describe("which figures the drawer offers", () => {
  it("the screen's filters, then its ranking, then the key figures, without repeats, at most 8", () => {
    const screen = {
      filters: { op: "and", children: [{ metric: "roic", cmp: ">", value: 0.1 }, { op: "or", children: [{ metric: "fcf_yield", cmp: ">", value: 0 }] }] },
      rank: { factors: [{ metric: "gross_margin", weight: 1 }, { metric: "roic", weight: 1 }] },
    } as unknown as Screen;
    expect(figuresFor(screen, ["revenue_ttm", "roic"])).toEqual(["roic", "fcf_yield", "gross_margin", "revenue_ttm"]);
    expect(figuresFor(null, ["a", "b"])).toEqual(["a", "b"]);
    expect(figuresFor(null, ["a", "b", "c"], 2)).toEqual(["a", "b"]);
  });
});
