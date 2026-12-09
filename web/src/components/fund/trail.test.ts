import { describe, expect, it } from "vitest";
import type { LedgerEvent } from "@/lib/fund";
import { checkSentence, decisionSentence, executionLines, proposalSentence, reviewSentence, trailOf, turnLines } from "./trail";

// Payloads in the shapes the engine writes: agents/debate.py (proposal, limit_check, decision),
// fund/broker.py (order, fill, order_rejected) and fund/reviews.py (outcome_review).
let seq = 0;
const ev = (event_type: string, ref_kind: string | null, ref_id: string | null, payload: Record<string, unknown>, session = "2026-03-02"): LedgerEvent =>
  ({ seq: ++seq, event_type, ref_kind, ref_id, session, payload, prev_hash: null, hash: `h${seq}`, created_at: "2026-03-02T21:00:00Z" }) as LedgerEvent;

const proposal = ev("proposal", "proposal", "P1", { ticker: "SYN0001", cik: "1", action: "buy", direction: "long", opening_size: 0, report_id: "R9", build_id: "b1", accessions: ["a1", "a2"] });
const check1 = ev("limit_check", "limit_check", "C1", { proposal_id: "P1", stage: "proposal", passed: true, max_size: 0.12, mandate_version: 1, failed: [] });
const check2 = ev("limit_check", "limit_check", "C2", { proposal_id: "P1", stage: "decision", passed: false, max_size: 0, mandate_version: 1, failed: ["Cash would fall under the 5.0% floor."] });
const decision = ev("decision", "decision", "D1", {
  proposal_id: "P1", ticker: "SYN0001", mode: "human", actor: "local", outcome: "resize", size: 0.08, reason: "Smaller until the next 10-Q.", exit_triggers: ["drawdown:-0.2"], build_id: "b1",
  turns: [
    { order: 2, agent: "risk", model: "claude-sonnet-5-5", prompt_version: "risk-v3", grounded: true, withheld: false },
    { order: 1, agent: "analyst", model: "claude-sonnet-5-5", prompt_version: "analyst-v4", grounded: true, withheld: false },
    { order: 3, agent: "pm", model: "claude-opus-5-5", prompt_version: "pm-v2", grounded: false, withheld: true },
  ],
  checks: [], cost_usd: 0.31,
});
const order = ev("order", "order", "O1", { broker: "paper", decision_id: "D1", quantity: 100, side: "buy", ticker: "SYN0001", fills_at_close_of: "2026-03-03" });
const fill = ev("fill", "fill", "F1", { order_id: "O1", quantity: 100, side: "buy", ticker: "SYN0001", price: 10.005, close: 10, slippage_bps: 5 }, "2026-03-03");
const review = ev("outcome_review", "outcome_review", "V1", { decision_id: "D1", horizon_days: 30, ticker: "SYN0001", price_return: 0.042, spy_price_return: 0.01, vs_spy: 0.032, exit_triggers_fired: [] }, "2026-04-02");
const nav = ev("nav", "nav", "N1", { nav: 1_000_000 });
// A direct order, with no decision, and its fill.
const direct = ev("order", "order", "O2", { broker: "paper", decision_id: null, quantity: 5, side: "sell", ticker: "SYN0002" });
const directFill = ev("fill", "fill", "F2", { order_id: "O2", quantity: 5, side: "sell", ticker: "SYN0002", price: 20 });
const events = [proposal, check1, check2, decision, order, fill, review, nav, direct, directFill];

describe("trailOf", () => {
  it("finds the same trail from any record of the trade", () => {
    for (const e of [proposal, check1, decision, order, fill, review]) {
      const t = trailOf(e, events)!;
      expect(t.proposalId).toBe("P1");
      expect(t.proposal).toBe(proposal);
      expect(t.checks).toEqual([check1, check2]);
      expect(t.decision).toBe(decision);
      expect(t.orders).toEqual([order]);
      expect(t.fills).toEqual([fill]);
      expect(t.reviews).toEqual([review]);
    }
  });

  it("gives a direct order its own fills and no decision", () => {
    const t = trailOf(directFill, events)!;
    expect(t.decision).toBeNull();
    expect(t.proposal).toBeNull();
    expect(t.orders).toEqual([direct]);
    expect(t.fills).toEqual([directFill]);
  });

  it("finds a proposal's trail before any decision exists", () => {
    const t = trailOf(check1, [proposal, check1])!;
    expect(t.proposal).toBe(proposal);
    expect(t.decision).toBeNull();
    expect(t.orders).toEqual([]);
  });

  it("keeps a rejection at submit with its decision", () => {
    const rej = ev("order_rejected", "order_request", "Q1", { stage: "submit", ticker: "SYN0001", side: "buy", requested_quantity: 100, decision_id: "D1", reason: "No price for the session." });
    const t = trailOf(rej, [...events, rej])!;
    expect(t.decision).toBe(decision);
    expect(t.rejections).toEqual([rej]);
  });

  it("has no trail for records outside a trade", () => {
    expect(trailOf(nav, events)).toBeNull();
  });
});

describe("trail sentences", () => {
  it("says who proposed what, from which report", () => {
    expect(proposalSentence(proposal)).toBe("Proposed: buy SYN0001 (long) on 2026-03-02, from research report R9, citing 2 filings.");
  });

  it("lists the turns in order, with model, prompt and grounding", () => {
    expect(turnLines(decision)).toEqual([
      "Analyst · claude-sonnet-5-5 · prompt analyst-v4 · grounded",
      "Risk · claude-sonnet-5-5 · prompt risk-v3 · grounded",
      "Portfolio manager · claude-opus-5-5 · prompt pm-v2 · withheld (failed grounding)",
    ]);
  });

  it("says what the limit checker found, with the failed limits in its own words", () => {
    expect(checkSentence(check1)).toBe("At proposal: within every limit, room for up to 12.0% of the fund (mandate version 1).");
    expect(checkSentence(check2)).toBe("At decision: failed (mandate version 1). Cash would fall under the 5.0% floor.");
  });

  it("says who decided, at what size and why", () => {
    expect(decisionSentence(decision)).toBe("local (human mode) approved at a smaller size at 8.0% of the fund on 2026-03-02. Reason: Smaller until the next 10-Q.");
    const blocked = ev("decision", "decision", "D2", { proposal_id: "P2", mode: "human", actor: "limit_checker", outcome: "reject", size: null, reason: null });
    expect(decisionSentence(blocked)).toBe("The limit checker (human mode) rejected on 2026-03-02. No reason was written.");
  });

  it("states the outcome the engine measured, without working anything out", () => {
    expect(reviewSentence(review)).toBe("30 days after the fill (2026-04-02): price return 4.2%, SPY 1.0%, +3.2 pp against SPY.");
  });

  it("puts orders and fills in ledger order", () => {
    expect(executionLines(trailOf(order, events)!)).toHaveLength(2);
  });
});
