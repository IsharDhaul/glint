import { describe, expect, it } from "vitest";
import cases from "../../mocks/valuation_dcf_cases.json";
import config from "../../mocks/valuation_config.json";
import defaults from "../../mocks/valuation_dcf.json";
import type { components } from "@/lib/api/types";
import { AssumptionError, mockDcf } from "./dcf";

type S = components["schemas"];
type Case = { ticker: string; kind: string; assumptions: S["DcfAssumptions"]; response?: S["DcfResponse"]; refused?: string };
const base = defaults as unknown as Record<string, S["DcfResponse"]>;
const cfg = config as unknown as S["DcfConfigResponse"];

const close = (a: number | null, b: number | null) => {
  if (a === null || b === null) return expect(a).toBe(b);
  expect(Math.abs(a - b)).toBeLessThanOrEqual(1e-9 * Math.max(1, Math.abs(b)));
};

// Mock mode's DCF is a port of the engine's method. It is only as good as this test: every case
// below was computed by the engine (`glint fixtures synthetic`), and the port must reproduce it.
describe("the mock DCF reproduces what the engine computed", () => {
  const all = cases as unknown as Case[];
  const answered = all.filter((c) => c.response);
  it("has cases for every branch", () => {
    expect(new Set(all.map((c) => c.kind))).toEqual(new Set(["value", "fcf_not_positive", "equity_not_positive", "not_applicable_sector", "foreign_price_basis", "refused"]));
  });
  for (const c of answered) {
    const label = `${c.ticker} (${c.kind}) at g=${String(c.assumptions.growth)} r=${String(c.assumptions.discount_rate)} gT=${String(c.assumptions.terminal_growth)} n=${String(c.assumptions.years)}`;
    it(label, () => {
      const want = c.response!;
      const got = mockDcf(base[c.ticker]!, { assumptions: c.assumptions, set_by: "person" }, cfg);
      expect(got.assumptions).toEqual(want.assumptions);
      expect(got.set_by).toBe(want.set_by);
      close(got.result.value_per_share, want.result.value_per_share);
      close(got.result.terminal_share, want.result.terminal_share);
      close(got.result.implied_growth, want.result.implied_growth);
      expect(got.result.note).toEqual(want.result.note);
      expect(got.inputs).toEqual(want.inputs);
    });
  }
  for (const c of all.filter((x) => x.refused)) {
    it(`refuses in the engine's words: ${c.refused}`, () => {
      expect(() => mockDcf(Object.values(base)[0]!, { assumptions: c.assumptions, set_by: "person" }, cfg)).toThrowError(AssumptionError);
      try {
        mockDcf(Object.values(base)[0]!, { assumptions: c.assumptions, set_by: "person" }, cfg);
      } catch (e) {
        expect((e as AssumptionError).problems.join("; ")).toBe(c.refused);
      }
    });
  }
  it("says a choice can't be labelled a default", () => {
    expect(() => mockDcf(Object.values(base)[0]!, { assumptions: { growth: 0.06, discount_rate: 0.09, terminal_growth: 0.025, years: 10 }, set_by: "default" }, cfg)).toThrowError(/means the configured defaults/);
  });
});
