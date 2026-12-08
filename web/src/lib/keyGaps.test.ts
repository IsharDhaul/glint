import { describe, expect, it } from "vitest";
import { keyGaps } from "./keyGaps";

const name = (id: string) => ({ market_cap: "Market cap", revenue_ttm: "Revenue (TTM)", roic: "ROIC" })[id] ?? id;

describe("keyGaps", () => {
  const metrics = {
    market_cap: { value: null, note: { code: "FOREIGN_PRICE_BASIS", message: "Reports in EUR; the US price isn't comparable." } },
    revenue_ttm: { value: null, note: { code: "MISSING_INPUT", message: "revenue: no TTM figures filed" } },
    roic: { value: 0.12 },
    operating_margin: { value: null },
  } as never;

  it("lists what has no value, with the build's own words as the reason", () => {
    expect(keyGaps(metrics, ["market_cap", "revenue_ttm", "roic"], name)).toEqual([
      { id: "market_cap", name: "Market cap", kind: "n/m", reason: "Reports in EUR; the US price isn't comparable." },
      { id: "revenue_ttm", name: "Revenue (TTM)", kind: "missing", reason: "revenue: no TTM figures filed" },
    ]);
  });
  it("says so when a value is missing and no reason was recorded (never invents one)", () => {
    expect(keyGaps(metrics, ["operating_margin"], (i) => i)[0]).toMatchObject({ kind: "missing", reason: "No value, and the build recorded no reason." });
  });
  it("skips ids the response doesn't carry and values that are present", () => expect(keyGaps(metrics, ["nope", "roic"], name)).toEqual([]));
});
