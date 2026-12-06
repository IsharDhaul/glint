import { describe, expect, it } from "vitest";
import research from "../../mocks/research.json";
import { claimLabel, claimSource, claimValue, isAssumption, metricClaim, type Report, revenueYears, sectionClaims } from "./research";

const report = (research as unknown as Record<string, { report: Report }>).SYN0001!.report;
const names = new Map([
  ["gross_margin", { name: "Gross margin" }],
  ["revenue_ttm", { name: "Revenue (TTM)" }],
  ["pe_ttm", { name: "P/E" }],
]);
const claim = (key: string) => report.claims.find((c) => c.key === key)!;

describe("research report helpers", () => {
  it("names a claim in words", () => {
    expect(claimLabel(claim("metric.gross_margin"), names)).toBe("Gross margin");
    expect(claimLabel(claim("history.revenue_ttm.fy.2021-12-04"), names)).toBe("Revenue (TTM), fiscal year to 2021-12-04");
    expect(claimLabel(claim("comps.pe_ttm.median"), names)).toBe("P/E, peer median");
    expect(claimLabel(claim("dcf.assumption.growth"), names)).toBe("DCF assumption: growth");
    expect(claimLabel(claim("metric.roic"), names)).toBe("roic"); // unknown to the dictionary: its id, never a guess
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

  it("finds the key figures and the revenue years", () => {
    expect(metricClaim(report, "market_cap")!.unit).toBe("usd");
    expect(metricClaim(report, "nope")).toBeNull();
    expect(revenueYears(report).map((c) => c.period_end)).toEqual(["2021-12-04", "2022-12-04", "2023-12-04", "2024-12-03", "2025-12-03"]);
  });
});
