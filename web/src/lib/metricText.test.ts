import { describe, expect, it } from "vitest";
import { splitDefinition } from "./metricText";

describe("splitDefinition", () => {
  it("takes the first sentence as the formula", () => {
    expect(splitDefinition("fcf_ttm / market_cap. Keeps negatives.")).toEqual({ formula: "fcf_ttm / market_cap", rules: "Keeps negatives." });
  });
  it("keeps decimals and bracketed parts inside the formula", () => {
    expect(splitDefinition("cfo / net_income, clamped at 0.5x.")).toEqual({ formula: "cfo / net_income, clamped at 0.5x", rules: "" });
    expect(splitDefinition("a / b. (Null if b ≤ 0.)").rules).toBe("(Null if b ≤ 0.)");
  });
  it("rewrites reason codes into words before splitting", () => {
    const { formula, rules } = splitDefinition("net_debt / ebitda_ttm. Null (NEGATIVE_DENOMINATOR) if EBITDA ≤ 0.");
    expect(formula).toBe("net_debt / ebitda_ttm");
    expect(rules).not.toMatch(/NEGATIVE_DENOMINATOR/);
  });
});
