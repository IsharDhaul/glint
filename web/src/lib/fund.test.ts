import { describe, expect, it } from "vitest";
import fund from "../../mocks/fund.json";
import ledger from "../../mocks/fund_ledger.json";
import positions from "../../mocks/fund_positions.json";
import { eventLabel, eventSentence, gauges, gaugeText, type LedgerEvent, type Limits, type Position, type Summary } from "./fund";

const events = ledger.events as unknown as LedgerEvent[];
const limits = (events.find((e) => e.event_type === "mandate_version")!.payload as unknown as { limits: Limits }).limits;
const held = positions.positions as unknown as Position[];
const summary = fund.summary as unknown as Summary;

describe("fund helpers", () => {
  it("measures the four limits from the fund's own positions and summary", () => {
    const g = Object.fromEntries(gauges(held, summary, limits).map((x) => [x.id, x]));
    const top = [...held].sort((a, b) => b.weight! - a.weight!)[0]!;
    expect(g.single_name!.subject).toBe(top.ticker);
    expect(g.single_name!.value).toBe(top.weight);
    expect(g.single_name!.breached).toBe(top.weight! > limits.single_name_max);
    const bySector = new Map<string, number>();
    for (const p of held) bySector.set(p.sector ?? "Unclassified", (bySector.get(p.sector ?? "Unclassified") ?? 0) + p.weight!);
    expect(g.sector!.value).toBeCloseTo(Math.max(...bySector.values()), 12);
    expect(g.cash!.value).toBe(summary.cash_weight); // the API's figure, not cash ÷ NAV
    expect(g.cash!.breached).toBe(false);
    expect(g.drawdown!.value).toBe(summary.drawdown);
    expect(g.drawdown!.used).toBeCloseTo(summary.drawdown! / limits.drawdown_brake, 12);
    // Weights and cash account for the whole fund (a check on the mock, not a figure the page shows).
    expect(held.reduce((n, p) => n + p.weight!, 0) + g.cash!.value!).toBeCloseTo(1, 6);
  });

  it("says a gauge in words, and flags a breach", () => {
    const [single, , cash, dd] = gauges(held, summary, limits);
    expect(gaugeText(single!)).toMatch(/^\d+\.\d% of a 15\.0% limit$/);
    expect(gaugeText(cash!)).toMatch(/^\d+\.\d%, floor 5\.0%$/);
    expect(gaugeText(dd!)).toBe("−5.4%, brake at −15.0%");
    const tight = gauges(held, summary, { ...limits, single_name_max: 0.01, drawdown_brake: -0.01 });
    expect(tight[0]!.breached).toBe(true);
    expect(tight[3]!.breached).toBe(true);
    expect(gaugeText({ ...single!, value: null })).toBe("No value yet");
  });

  it("leaves the cash gauge empty when the API has no cash weight", () => {
    const cash = gauges(held, { ...summary, cash_weight: null }, limits)[2]!;
    expect(cash.value).toBeNull();
    expect(cash.used).toBeNull();
    expect(cash.breached).toBe(false);
    expect(gaugeText(cash)).toBe("No value yet");
  });

  it("writes one plain sentence per ledger event", () => {
    const first = (t: string) => events.find((e) => e.event_type === t)!;
    expect(eventSentence(first("fund_init"))).toBe("Started with $1.00M, paper money only.");
    expect(eventSentence(first("mandate_version"))).toBe("Mandate version 1 set.");
    expect(eventSentence(first("order"))).toBe("Buy 3,532 SYN0001, to fill at the close of 2025-07-21.");
    expect(eventSentence(first("fill"))).toBe("Bought 3,532 SYN0001 at $33.25 (close $33.23, 5.0 bps slippage).");
    expect(eventSentence(first("nav"))).toBe("Fund value $1.00M, drawdown 0.0%.");
    expect(eventLabel(first("fill"))).toBe("Fill");
  });

  it("an event it doesn't know says only what kind of record it is", () => {
    const odd = { ...events[0]!, event_type: "room_error", ref_kind: "debate", payload: {} } as unknown as LedgerEvent;
    expect(eventSentence(odd)).toBe("Room error recorded (debate).");
    expect(eventSentence({ ...odd, payload: { reason: "grounding failed twice" } } as unknown as LedgerEvent)).toBe("Room error: grounding failed twice");
  });
});
