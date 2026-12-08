import { describe, expect, it } from "vitest";
import config from "../../mocks/valuation_config.json";
import cases from "../../mocks/valuation_dcf_cases.json";
import defaults from "../../mocks/valuation_dcf.json";
import type { components } from "./api/types";
import { bounds, type Choice, defaultsOf, rangeText, requestFor, sameChoice, setField, slidersCanHelp, valueText } from "./valuation";

type S = components["schemas"];
const cfg = config as unknown as S["DcfConfigResponse"];
const base = defaults as unknown as Record<string, S["DcfResponse"]>;
const d0: Choice = defaultsOf(cfg);

describe("the slider state follows the server's config", () => {
  it("starts at the config's defaults", () => expect(d0).toEqual({ growth: 0.05, discount_rate: 0.09, terminal_growth: 0.025, years: 10 }));

  it("limits each slider to the config's range", () => {
    const b = bounds(d0, cfg);
    expect(b.growth).toEqual({ min: -0.1, max: 0.25 });
    expect(b.years).toEqual({ min: 1, max: 10 });
    expect(setField(d0, "growth", 0.9, cfg).growth).toBe(0.25);
    expect(setField(d0, "growth", -0.9, cfg).growth).toBe(-0.1);
    expect(setField(d0, "years", 14, cfg).years).toBe(10);
    expect(setField(d0, "years", 0, cfg).years).toBe(1);
  });

  it("snaps to the step so 0.1 + 0.2 never shows as 30.000000000000004%", () => {
    expect(setField(d0, "growth", 0.1 + 0.2, cfg).growth).toBe(0.3 > 0.25 ? 0.25 : 0.3);
    expect(setField(d0, "growth", 0.0749, cfg).growth).toBe(0.075);
    expect(setField(d0, "years", 6.4, cfg).years).toBe(6);
  });

  it("keeps the discount rate the minimum gap above terminal growth, from either side", () => {
    // 2.5% terminal growth floors the discount rate at 4.5%: below the config's own 5%, so 5% stays.
    expect(bounds(d0, cfg).discount_rate.min).toBe(0.05);
    const high = setField(d0, "terminal_growth", 0.04, cfg); // 4% terminal: discount must be >= 6%
    expect(bounds(high, cfg).discount_rate.min).toBe(0.06);
    expect(setField(high, "discount_rate", 0.05, cfg).discount_rate).toBe(0.06);
    const low = setField(d0, "discount_rate", 0.05, cfg); // 5% discount: terminal may be at most 3%
    expect(bounds(low, cfg).terminal_growth.max).toBe(0.03);
    expect(setField(low, "terminal_growth", 0.04, cfg).terminal_growth).toBe(0.03);
  });

  it("never lets any reachable combination fall outside what the server accepts", () => {
    let c = d0;
    for (const [f, v] of [["terminal_growth", 0.04], ["discount_rate", 0.05], ["terminal_growth", 0.04], ["growth", 1], ["years", 99], ["discount_rate", 0]] as const) c = setField(c, f, v, cfg);
    expect(c.discount_rate - c.terminal_growth).toBeGreaterThanOrEqual(cfg.min_discount_minus_terminal - 1e-12);
    expect(c.discount_rate).toBeGreaterThanOrEqual(cfg.discount_rate.min);
  });

  it("knows when the sliders are back at the defaults, and sends a choice as a person's", () => {
    expect(sameChoice(d0, defaultsOf(cfg))).toBe(true);
    expect(sameChoice(d0, setField(d0, "growth", 0.06, cfg))).toBe(false);
    expect(requestFor(setField(d0, "growth", 0.06, cfg))).toEqual({ assumptions: { growth: 0.06, discount_rate: 0.09, terminal_growth: 0.025, years: 10 }, set_by: "person" });
  });

  it("says values and ranges in words", () => {
    expect(valueText("growth", 0.05)).toBe("5.0%");
    expect(valueText("years", 1)).toBe("1 year");
    expect(valueText("years", 10)).toBe("10 years");
    expect(rangeText("growth", { min: -0.1, max: 0.25 })).toBe("−10.0% to 25.0%");
  });
});

describe("when the sliders can change the answer", () => {
  const by = (pred: (r: S["DcfResponse"]) => boolean) => Object.values(base).filter(pred);
  it("is true with a value", () => {
    for (const r of by((x) => x.result.value_per_share !== null)) expect(slidersCanHelp(r)).toBe(true);
  });
  it("is false when free cash flow isn't positive: no growth rate values a negative cash flow", () => {
    const rs = by((x) => x.result.note?.code === "NEGATIVE_DENOMINATOR" && (x.inputs.find((i) => i.name === "fcf_ttm")?.value ?? 1) <= 0);
    expect(rs.length).toBeGreaterThan(0);
    for (const r of rs) expect(slidersCanHelp(r)).toBe(false);
  });
  it("is true when net debt outweighs the value but cash flow is positive: a higher growth rate cures it", () => {
    const rs = by((x) => x.result.value_per_share === null && x.result.note?.code === "NEGATIVE_DENOMINATOR" && (x.inputs.find((i) => i.name === "fcf_ttm")?.value ?? 0) > 0);
    expect(rs.length).toBeGreaterThan(0);
    for (const r of rs) expect(slidersCanHelp(r)).toBe(true);
  });
  it("is false for a sector or price basis the DCF doesn't suit", () => {
    const rs = by((x) => ["NOT_APPLICABLE_SECTOR", "FOREIGN_PRICE_BASIS"].includes(x.result.note?.code ?? ""));
    expect(rs.length).toBeGreaterThan(0);
    for (const r of rs) expect(slidersCanHelp(r)).toBe(false);
  });
});

describe("slidersCanHelp is pinned to what the engine computed", () => {
  type Case = { ticker: string; response?: S["DcfResponse"] };
  const recorded = cases as unknown as Case[];
  const tickers = [...new Set(recorded.filter((c) => c.response).map((c) => c.ticker))];
  it("covers the branches", () => expect(tickers.length).toBeGreaterThanOrEqual(6));
  it("says no only where no recorded choice ever gave a value", () => {
    for (const t of tickers) {
      const some = recorded.some((c) => c.ticker === t && c.response?.result.value_per_share != null);
      if (!slidersCanHelp(base[t]!)) expect(some, `${t}: sliders were switched off but a recorded choice gives a value`).toBe(false);
    }
  });
  it("says yes wherever a recorded choice gave a value", () => {
    for (const t of tickers) {
      if (recorded.some((c) => c.ticker === t && c.response?.result.value_per_share != null)) expect(slidersCanHelp(base[t]!), t).toBe(true);
    }
  });
});
