import { describe, expect, it } from "vitest";
import type { components } from "./api/types";
import { blocker, caution, costView, spentDuring } from "./generate";

type Usage = components["schemas"]["UsageResponse"];
const usage = (over: Partial<Usage> = {}): Usage => ({
  build_id: null, month: "2026-12-01", spent_usd: 1, monthly_budget_usd: 50, run_budget_usd: 1, warn_fraction: 0.8, calls: 0, cache_hits: 0, by_purpose: [], model_available: true, ...over,
});

describe("costView", () => {
  it("has no estimate without earlier section calls: a cap, not a guess", () => {
    const c = costView(usage(), 8);
    expect(c.perSection).toBeNull();
    expect(c.estimate).toBeNull();
    expect(c.runCap).toBe(1);
    expect(c.remaining).toBe(49);
  });
  it("estimates from this person's own section calls, times the report's sections", () => {
    const c = costView(usage({ by_purpose: [{ purpose: "agent_pm", calls: 2, cost_usd: 9 }, { purpose: "research_section", calls: 8, cost_usd: 0.08 }] }), 8);
    expect(c.sectionCalls).toBe(8);
    expect(c.perSection).toBeCloseTo(0.01);
    expect(c.estimate).toBeCloseTo(0.08);
  });
  it("gives no total when the report's section count isn't known yet", () => {
    const c = costView(usage({ by_purpose: [{ purpose: "research_section", calls: 8, cost_usd: 0.08 }] }), null);
    expect(c.perSection).toBeCloseTo(0.01);
    expect(c.estimate).toBeNull();
  });
});

describe("blocker", () => {
  it("is null when a run can start", () => expect(blocker(usage())).toBeNull());
  it("names a missing model key", () => expect(blocker(usage({ model_available: false }))).toMatchObject({ kind: "no_model" }));
  it("names a spent budget, and what the budget is", () => {
    const b = blocker(usage({ spent_usd: 50 }));
    expect(b?.kind).toBe("budget");
    expect(b?.text).toContain("$50.00");
  });
  it("does not stop a run because an average says it may not fit: that is a caution", () => {
    const u = usage({ spent_usd: 49.95, by_purpose: [{ purpose: "research_section", calls: 8, cost_usd: 0.8 }] });
    expect(blocker(u)).toBeNull();
    expect(caution(u, 8)).toContain("about $0.80 and $0.05 of this month's budget is left");
    expect(caution(usage(), 8)).toBeNull();
    expect(caution(usage({ by_purpose: [{ purpose: "research_section", calls: 8, cost_usd: 0.08 }] }), 8)).toBeNull();
  });
});

describe("spentDuring", () => {
  it("is the meter's own difference", () => expect(spentDuring(usage({ spent_usd: 1 }), usage({ spent_usd: 1.07 }))).toBeCloseTo(0.07));
  it("is null when a figure is missing or the month turned over", () => {
    expect(spentDuring(undefined, usage())).toBeNull();
    expect(spentDuring(usage({ spent_usd: 40 }), usage({ spent_usd: 0 }))).toBeNull();
  });
});
