import { describe, expect, it } from "vitest";
import openapi from "../../../../contracts/openapi.json";
import { DEFAULT_UNIVERSE, effectiveUniverse, emptyScreen } from "./defaults";
import { universeChips } from "./universe";

describe("defaults mirror the contract", () => {
  it("scalar Universe defaults match contracts/openapi.json", () => {
    const props = openapi.components.schemas.Universe.properties as Record<string, { default?: unknown }>;
    for (const [k, p] of Object.entries(props)) {
      if ("default" in p) expect(DEFAULT_UNIVERSE[k as keyof typeof DEFAULT_UNIVERSE], k).toEqual(p.default);
    }
  });

  it("empty screen uses the contract's limit and near_misses defaults", () => {
    const props = openapi.components.schemas.Screen.properties as Record<string, { default?: unknown }>;
    const s = emptyScreen();
    expect(s.limit).toBe(props.limit?.default);
    expect(s.near_misses).toBe(props.near_misses?.default);
  });

  it("effectiveUniverse overlays given fields only", () => {
    const e = effectiveUniverse({ include_foreign_filers: false, include_stale: false, include_no_facts: false, avg_dollar_volume_min: null });
    expect(e.avg_dollar_volume_min).toBeNull();
    expect(e.exclude_kinds).toEqual(["spac", "fund", "shell", "no_common_equity"]);
  });
});

describe("universeChips", () => {
  it("default universe", () => {
    expect(universeChips(undefined).map((c) => c.label)).toEqual([
      "US",
      "US exchanges",
      "ex-SPACs/funds/shells/no-common",
      "≥ $1.00M/day",
      "ex-stale",
      "ex-no XBRL",
    ]);
  });

  it("narrowed universe shows every rule, each with a way back", () => {
    const chips = universeChips({
      exchanges: ["NYSE", "Nasdaq"],
      sectors_exclude: ["Banks", "Utilities"],
      include_foreign_filers: false,
      include_stale: false,
      include_no_facts: false,
      market_cap_min: 300e6,
      market_cap_max: 2e9,
      avg_dollar_volume_min: 1e6,
      max_days_since_filing: 450,
    });
    expect(chips.map((c) => c.label)).toEqual([
      "US",
      "NYSE + Nasdaq",
      "ex-SPACs/funds/shells/no-common",
      "ex-Banks, Utilities",
      "$300M–$2.00B",
      "≥ $1.00M/day",
      "ex-foreign filers",
      "ex-stale",
      "ex-no XBRL",
      "filed ≤ 450 d ago",
    ]);
    expect(chips.find((c) => c.label === "$300M–$2.00B")?.clear).toEqual({ market_cap_min: null, market_cap_max: null });
    expect(chips.find((c) => c.label === "US")?.clear).toBeNull();
  });
});
