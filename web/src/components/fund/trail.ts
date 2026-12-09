// A trade's trail through the ledger (WT-55, principle 5): who proposed it, what the limit
// checker said, who decided and why, the orders and fills, and the outcome reviews. Pure: it
// follows the ids the engine writes into each payload (agents/debate.py, fund/broker.py,
// fund/reviews.py) and formats what they state. It computes no figure.

import type { LedgerEvent } from "@/lib/fund";
import { eventSentence } from "@/lib/fund";
import { formatCount, formatDate, formatFrac, formatPp } from "@/lib/format";

/** The record types that belong to a trade, and so open to show its trail. */
export const TRAIL_TYPES = new Set(["proposal", "limit_check", "decision", "order", "fill", "order_rejected", "outcome_review"]);

export type Trail = {
  proposalId: string | null;
  proposal: LedgerEvent | null;
  checks: LedgerEvent[];
  decision: LedgerEvent | null;
  orders: LedgerEvent[];
  fills: LedgerEvent[];
  rejections: LedgerEvent[];
  reviews: LedgerEvent[];
};

const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** The trail of the trade `e` belongs to, or null for records that aren't part of one. */
export function trailOf(e: LedgerEvent, events: readonly LedgerEvent[]): Trail | null {
  if (!TRAIL_TYPES.has(e.event_type)) return null;
  const byRef = (type: string, id: string | null) => (id === null ? null : (events.find((x) => x.event_type === type && x.ref_id === id) ?? null));

  // Walk up to the order and the decision, whichever record was opened.
  let orderId: string | null = null;
  let decisionId: string | null = null;
  let proposalId: string | null = null;
  switch (e.event_type) {
    case "order":
      orderId = e.ref_id;
      decisionId = str(e.payload.decision_id);
      break;
    case "fill":
      orderId = str(e.payload.order_id);
      break;
    case "order_rejected":
      // At submit the order never existed (its decision is in the payload); at fill, ref_id is the order.
      if (e.ref_kind === "order") orderId = e.ref_id;
      decisionId = str(e.payload.decision_id);
      break;
    case "decision":
      decisionId = e.ref_id;
      break;
    case "outcome_review":
      decisionId = str(e.payload.decision_id);
      break;
    case "proposal":
      proposalId = e.ref_id;
      break;
    case "limit_check":
      proposalId = str(e.payload.proposal_id);
      break;
  }
  if (orderId !== null && decisionId === null) decisionId = str(byRef("order", orderId)?.payload.decision_id);

  const decision = decisionId !== null ? byRef("decision", decisionId) : proposalId !== null ? (events.find((x) => x.event_type === "decision" && x.payload.proposal_id === proposalId) ?? null) : null;
  if (decision !== null) {
    decisionId = decision.ref_id;
    proposalId ??= str(decision.payload.proposal_id);
  }

  // Walk down: the decision's orders (or the one order, when no decision is linked), their fills.
  const orders = decisionId !== null ? events.filter((x) => x.event_type === "order" && x.payload.decision_id === decisionId) : [byRef("order", orderId)].filter((x): x is LedgerEvent => x !== null);
  const orderIds = new Set(orders.map((o) => o.ref_id));
  const fills = events.filter((x) => x.event_type === "fill" && orderIds.has(str(x.payload.order_id)));
  const rejections = events.filter((x) => x.event_type === "order_rejected" && ((x.ref_kind === "order" && orderIds.has(x.ref_id)) || (decisionId !== null && x.payload.decision_id === decisionId) || x === e));
  return {
    proposalId,
    proposal: byRef("proposal", proposalId),
    checks: proposalId === null ? [] : events.filter((x) => x.event_type === "limit_check" && x.payload.proposal_id === proposalId),
    decision,
    orders,
    fills,
    rejections,
    reviews: decisionId === null ? [] : events.filter((x) => x.event_type === "outcome_review" && x.payload.decision_id === decisionId),
  };
}

const AGENT: Record<string, string> = { analyst: "Analyst", risk: "Risk", pm: "Portfolio manager" };
const STAGE: Record<string, string> = { proposal: "At proposal", revision: "After the revision", decision: "At decision" };
const OUTCOME: Record<string, string> = { approve: "approved", resize: "approved at a smaller size", reject: "rejected" };
// Who decided (agents/store.py and agents/debate.py): the owner, the PM agent in autonomous mode,
// the limit checker when no trade fits, or the room when an error stopped the debate.
const ACTOR: Record<string, string> = { "agent:pm": "The portfolio manager agent", limit_checker: "The limit checker", room_error: "The room (an error stopped the debate)" };

export function proposalSentence(p: LedgerEvent): string {
  const t = str(p.payload.ticker) ?? "a company";
  const action = str(p.payload.action) ?? "trade";
  const direction = str(p.payload.direction);
  const accessions = Array.isArray(p.payload.accessions) ? p.payload.accessions.length : null;
  const report = str(p.payload.report_id);
  return `Proposed: ${action} ${t}${direction ? ` (${direction})` : ""}${p.session ? ` on ${formatDate(p.session)}` : ""}${report ? `, from research report ${report}` : ""}${accessions !== null ? `, citing ${formatCount(accessions)} ${accessions === 1 ? "filing" : "filings"}` : ""}.`;
}

/** Each agent's turn, in order: who spoke, on which model and prompt, and the grounding result. */
export function turnLines(d: LedgerEvent): string[] {
  const turns = Array.isArray(d.payload.turns) ? (d.payload.turns as Record<string, unknown>[]) : [];
  return [...turns]
    .sort((a, b) => (num(a.order) ?? 0) - (num(b.order) ?? 0))
    .map((t) => {
      const agent = str(t.agent);
      const grounding = t.withheld === true ? "withheld (failed grounding)" : t.grounded === true ? "grounded" : t.grounded === false ? "not grounded" : null;
      return [agent ? (AGENT[agent] ?? agent) : "An agent", str(t.model), str(t.prompt_version) ? `prompt ${str(t.prompt_version)}` : null, grounding].filter(Boolean).join(" · ");
    });
}

export function checkSentence(c: LedgerEvent): string {
  const stage = str(c.payload.stage);
  const label = stage ? (STAGE[stage] ?? stage) : "Limit check";
  const failed = Array.isArray(c.payload.failed) ? (c.payload.failed as unknown[]).filter((s): s is string => typeof s === "string") : [];
  const max = num(c.payload.max_size);
  const version = num(c.payload.mandate_version);
  const mandate = version !== null ? ` (mandate version ${formatCount(version)})` : "";
  if (c.payload.passed === true) return `${label}: within every limit${max !== null ? `, room for up to ${formatFrac(max)} of the fund` : ""}${mandate}.`;
  return `${label}: failed${mandate}. ${failed.join(" ")}`.trim();
}

export function decisionSentence(d: LedgerEvent): string {
  const who = str(d.payload.actor);
  const actor = who === null ? "Someone" : (ACTOR[who] ?? who);
  const mode = str(d.payload.mode);
  const outcome = str(d.payload.outcome);
  const size = num(d.payload.size);
  const reason = str(d.payload.reason);
  const said = outcome ? (OUTCOME[outcome] ?? outcome) : "decided";
  return `${actor}${mode ? ` (${mode} mode)` : ""} ${said}${size !== null ? ` at ${formatFrac(size)} of the fund` : ""}${d.session ? ` on ${formatDate(d.session)}` : ""}.${reason ? ` Reason: ${reason}` : " No reason was written."}`;
}

export function exitTriggers(d: LedgerEvent): string[] {
  return Array.isArray(d.payload.exit_triggers) ? (d.payload.exit_triggers as unknown[]).filter((s): s is string => typeof s === "string") : [];
}

export function reviewSentence(r: LedgerEvent): string {
  const h = num(r.payload.horizon_days);
  const ret = num(r.payload.price_return);
  const spy = num(r.payload.spy_price_return);
  const vs = num(r.payload.vs_spy);
  const fired = Array.isArray(r.payload.exit_triggers_fired) ? (r.payload.exit_triggers_fired as unknown[]).filter((s): s is string => typeof s === "string") : [];
  const head = `${h !== null ? `${formatCount(h)} days` : "Review"} after the fill${r.session ? ` (${formatDate(r.session)})` : ""}`;
  const body = ret === null ? "no price to measure against" : `price return ${formatFrac(ret)}${spy !== null ? `, SPY ${formatFrac(spy)}` : ""}${vs !== null ? `, ${formatPp(vs)} against SPY` : ""}`;
  return `${head}: ${body}.${fired.length ? ` Exit triggers fired: ${fired.join(", ")}.` : ""}`;
}

/** Orders, fills and rejections as the ledger's own sentences, oldest first. */
export function executionLines(t: Trail): string[] {
  return [...t.orders, ...t.fills, ...t.rejections].sort((a, b) => a.seq - b.seq).map(eventSentence);
}
