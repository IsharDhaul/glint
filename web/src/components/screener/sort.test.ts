import { describe, expect, it } from "vitest";
import { nextSort } from "@/lib/screen/columns";
import type { Screen } from "@/lib/screen/types";
import { nextSortShift, sortKeys } from "./sort";

const base = { dsl_version: 1, universe: {}, filter: null } as unknown as Screen;
const shift = (s: Screen, col: string, numeric = true) => ({ ...s, sort: nextSortShift(s, col, numeric, () => nextSort(s, col, numeric)) }) as Screen;

describe("shift-click sort", () => {
  it("adds a tie-breaker after the default sort, making the default explicit", () => {
    const s = shift(base, "roic");
    expect(s.sort).toEqual({ by: "ticker", dir: "asc", then: [{ by: "roic", dir: "desc" }] });
    expect(sortKeys(s).map((k) => k.by)).toEqual(["ticker", "roic"]);
  });

  it("starts text ascending, flips on the second shift-click and removes on the third", () => {
    const s0 = { ...base, sort: { by: "roic", dir: "desc" } } as Screen;
    const s1 = shift(s0, "sector", false);
    expect(s1.sort?.then).toEqual([{ by: "sector", dir: "asc" }]);
    const s2 = shift(s1, "sector", false);
    expect(s2.sort?.then).toEqual([{ by: "sector", dir: "desc" }]);
    const s3 = shift(s2, "sector", false);
    expect(s3.sort).toEqual({ by: "roic", dir: "desc" });
  });

  it("keeps at most two tie-breakers: a third replaces the last", () => {
    let s = { ...base, sort: { by: "roic", dir: "desc" } } as Screen;
    s = shift(shift(shift(s, "pe_ttm"), "fcf_margin"), "net_debt_to_ebitda");
    expect(s.sort?.then?.map((k) => k.by)).toEqual(["pe_ttm", "net_debt_to_ebitda"]);
  });

  it("on the first key works as a plain click, which drops the tie-breakers", () => {
    const s = shift({ ...base, sort: { by: "roic", dir: "desc", then: [{ by: "pe_ttm", dir: "asc" }] } } as Screen, "roic");
    expect(s.sort).toEqual({ by: "roic", dir: "asc" });
  });
});
