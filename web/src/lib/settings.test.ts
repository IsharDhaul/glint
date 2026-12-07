import { describe, expect, it } from "vitest";
import ledger from "../../mocks/fund_ledger.json";
import room from "../../mocks/room.json";
import { LIMIT_ROWS, limitInput, limitsFrom, limitText, type Limits, sameLimits, spendGroups, spentShare, type Usage } from "./settings";

const limits = (ledger.events.find((e) => e.event_type === "mandate_version")!.payload as unknown as { limits: Limits }).limits;
const usage = (room as unknown as { usage: Usage }).usage;
const row = (key: string) => LIMIT_ROWS.find((r) => r.key === key)!;

describe("settings helpers", () => {
  it("every limit but shorts has a row, in plain words", () => {
    expect(new Set(LIMIT_ROWS.map((r) => r.key))).toEqual(new Set(Object.keys(limits).filter((k) => k !== "allow_shorts")));
    expect(limitText(row("single_name_max"), limits)).toBe("15.0%");
    expect(limitText(row("drawdown_brake"), limits)).toBe("15.0%");
    expect(limitText(row("stale_price_max_sessions"), limits)).toBe("1 session");
    expect(limitText(row("stale_price_max_sessions"), { ...limits, stale_price_max_sessions: null })).toBe("Not set");
  });

  it("fields round-trip: what is shown in a field parses back to the same limits", () => {
    const typed = Object.fromEntries(LIMIT_ROWS.map((r) => [r.key, limitInput(r, limits)]));
    expect(typed.single_name_max).toBe("15");
    expect(typed.drawdown_brake).toBe("15");
    const out = limitsFrom(limits, typed);
    expect(out.errors).toBeNull();
    expect(sameLimits(out.limits!, limits)).toBe(true);
  });

  it("a change makes different limits; shorts stay off", () => {
    const out = limitsFrom(limits, { single_name_max: "12.5" });
    expect(out.limits!.single_name_max).toBe(0.125);
    expect(out.limits!.allow_shorts).toBe(false);
    expect(sameLimits(out.limits!, limits)).toBe(false);
  });

  it("says what is wrong with a field, in the API's own ranges", () => {
    const out = limitsFrom(limits, { single_name_max: "0", cash_floor: "100", drawdown_brake: "abc", stale_price_max_sessions: "1.5", slippage_bps: "-1" });
    expect(out.limits).toBeNull();
    expect(Object.keys(out.errors!).sort()).toEqual(["cash_floor", "drawdown_brake", "single_name_max", "slippage_bps", "stale_price_max_sessions"]);
    expect(out.errors!.drawdown_brake).toBe("Enter a number.");
  });

  it("groups model spend by what it was for and never past the budget", () => {
    const groups = spendGroups(usage);
    expect(groups.map((g) => g.label)).toEqual(["Debates"]);
    expect(groups[0]!.calls).toBe(usage.calls);
    expect(groups[0]!.cost).toBeCloseTo(usage.spent_usd, 9);
    expect(spendGroups({ by_purpose: [{ purpose: "mystery", calls: 1, cost_usd: 1 }] })[0]!.label).toBe("Other");
    expect(spentShare(usage)).toBeCloseTo(usage.spent_usd / usage.monthly_budget_usd, 9);
    expect(spentShare({ spent_usd: 80, monthly_budget_usd: 50 })).toBe(1);
  });
});
