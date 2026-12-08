import { describe, expect, it } from "vitest";
import research from "../../mocks/research.json";
import { claimLabel, claimSource, claimValue, isAssumption, metricClaim, type Report, revenueYears, sectionClaims } from "./research";

const report = (research as unknown as Record<string, { report: Report }>).SYN0001!.report;
const names = new Map([
  ["gross_margin", { name: "Gross margin" }],
  ["revenue_ttm", { name: "Revenue (TTM)" }],
  ["pe_ttm", { name: "P/E" }],
]);
const withDcf = (research as unknown as Record<string, { report: Report }>).SYN0004!.report; // a company whose DCF has a value
const dcfClaim = (key: string) => withDcf.claims.find((c) => c.key === key)!;
const claim = (key: string) => report.claims.find((c) => c.key === key)!;

describe("research report helpers", () => {
  it("names a claim in words", () => {
    expect(claimLabel(claim("metric.gross_margin"), names)).toBe("Gross margin");
    expect(claimLabel(claim("history.revenue_ttm.fy.2021-12-04"), names)).toBe("Revenue (TTM), fiscal year to 2021-12-04");
    expect(claimLabel(claim("comps.pe_ttm.median"), names)).toBe("P/E, peer median");
    expect(claimLabel(claim("dcf.assumption.growth"), names)).toBe("DCF assumption: growth");
    expect(claimLabel(claim("metric.roic"), names)).toBe("roic"); // unknown to the dictionary: its id, never a guess
  });

  it("names and shows the DCF's own figures: a per-share value is a price, a share count is a count", () => {
    expect(claimLabel(dcfClaim("dcf.value_per_share"), names)).toBe("DCF value per share");
    expect(claimLabel(dcfClaim("dcf.terminal_share"), names)).toBe("DCF: terminal value's share of the total");
    expect(claimLabel(dcfClaim("dcf.implied_growth"), names)).toBe("DCF: growth the price implies");
    expect(claimValue(dcfClaim("dcf.value_per_share"))).toBe("$3,672.95");
    expect(claimValue(dcfClaim("dcf.input.price"))).toBe("$405.85");
    expect(claimValue(dcfClaim("dcf.input.diluted_shares"))).toBe("581,797"); // not "581,797.40", not currency
  });

  it("shows a value in its own unit, and a count of years as a count", () => {
    expect(claimValue(claim("metric.gross_margin"))).toBe("64.4%");
    expect(claimValue(claim("comps.pe_ttm.median"))).toBe("78.5x");
    expect(claimValue(claim("dcf.assumption.years"))).toBe("10 years");
  });

  it("says where a figure comes from", () => {
    expect(claimSource(claim("metric.price"))).toBe("Market price (tier 2), daily close, as of 2026-01-01");
    expect(claimSource(claim("metric.gross_margin"))).toBe("Glint metric, trailing twelve months");
    expect(isAssumption(claim("dcf.assumption.growth"))).toBe(true);
    expect(isAssumption(claim("metric.price"))).toBe(false);
  });

  it("every claim id a section cites resolves, and history is pulled out oldest first", () => {
    const ids = new Set(report.claims.map((c) => c.id));
    for (const s of report.sections) {
      expect(s.claim_ids.every((id) => ids.has(id))).toBe(true);
      const { figures, history } = sectionClaims(s, report);
      expect(figures.length + history.reduce((n, h) => n + h.points.length, 0)).toBe(s.claim_ids.length);
      for (const h of history) expect(h.points.map((p) => p.period_end)).toEqual([...h.points.map((p) => p.period_end)].sort());
    }
  });

  // Keys the synthetic build never makes (it has no filing text), found on a real build (WT-52).
  it("names line items, customer percentages and the next filing in words, never the raw key", () => {
    const like = (key: string, extra: Partial<Report["claims"][number]> = {}) => ({ ...claim("metric.gross_margin"), key, ...extra });
    expect(claimLabel(like("line.revenue.ttm"), names)).toBe("Revenue (TTM)");
    expect(claimLabel(like("line.total_debt.mrq"), names)).toBe("Total debt (latest quarter)");
    expect(claimLabel(like("line.dividends_paid.ttm"), names)).toBe("Dividends paid (TTM)");
    expect(claimLabel(like("filing.customer.0.1"), names)).toBe("Percentage in the annual report's passage on major customers");
    expect(claimLabel(like("catalyst.next_filing.days"), names)).toBe("Days to the next filing deadline");
    // Flag evidence that isn't a metric uses the flag's own name for it (as the company page does).
    expect(claimLabel(like("flag.earnings_without_cash.cfo_fy0"), names)).toBe("Flag evidence (earnings without cash): Operating cash flow, latest fiscal year");
    expect(claimLabel(like("flag.receivables.dso_change_yoy"), names)).toBe("Flag evidence (receivables): Days sales outstanding, change in a year");
    expect(claimLabel(like("flag.margins.gross_margin"), names)).toBe("Flag evidence (margins): Gross margin");
  });

  // `build` marks a figure computed for this build (a flag rule's own ratio): no period to name.
  it("never shows the raw basis word 'build'", () => {
    const flagRatio = { ...claim("metric.gross_margin"), key: "flag.receivables.dso_change_yoy", basis: "build" as Report["claims"][number]["basis"], period_end: null, filed: null };
    expect(claimSource(flagRatio)).toBe("Glint metric");
  });

  it("says 'price and filings' only when a price is involved", () => {
    const tiers = new Map([
      ["roic", { name: "ROIC", tier: "sec" }],
      ["pe_ttm", { name: "P/E", tier: "price" }],
    ]);
    expect(claimSource(claim("metric.roic"), tiers)).toBe("Glint metric, twelve-month flows and the balance sheet");
    expect(claimSource(claim("metric.pe_ttm"), tiers)).toBe("Glint metric, price and filings, as of 2026-01-01");
    expect(claimSource(claim("comps.pe_ttm.median"), tiers)).toMatch(/^Valuation calculation, price and filings/);
    // With no registry to ask, it claims no more than "mixed".
    expect(claimSource(claim("metric.roic"))).toBe("Glint metric, mixed periods");
  });

  it("finds the key figures and the revenue years", () => {
    expect(metricClaim(report, "market_cap")!.unit).toBe("usd");
    expect(metricClaim(report, "nope")).toBeNull();
    expect(revenueYears(report).map((c) => c.period_end)).toEqual(["2021-12-04", "2022-12-04", "2023-12-04", "2024-12-03", "2025-12-03"]);
  });
});
