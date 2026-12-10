// The agent room's pure helpers (WT-48): reading a turn's output safely, ordering turns and
// mandate checks into one timeline, and the size a decision may take. The engine decides
// everything; this only arranges what the API returns.

import type { components } from "./api/types";
import { formatCount, formatFrac } from "./format";

type S = components["schemas"];
export type Debate = S["Debate"];
export type Turn = S["AgentTurn"];
export type Check = S["LimitCheck"];
export type Role = S["AgentRole"];

export const ROLE_LABEL: Record<Role, string> = {
  analyst: "Analyst",
  risk: "Risk manager",
  pm: "Portfolio manager",
};
export const STATUS_LABEL: Record<S["DebateStatus"], string> = {
  running: "In progress",
  awaiting_decision: "Waiting for your decision",
  decided: "Decided",
  blocked: "Blocked by the mandate",
  withheld: "Withheld: a turn didn't pass its checks",
  no_action: "No action",
};
export const OUTCOME_LABEL: Record<S["DecisionOutcome"], string> = {
  approve: "Approved",
  resize: "Approved at a smaller size",
  reject: "Rejected",
};
const STAGE_LABEL: Record<S["LimitStage"], string> = {
  proposal: "the proposal",
  revision: "the revised proposal",
  decision: "the decision",
};
export const stageLabel = (c: Check) => STAGE_LABEL[c.stage];

const num = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;
const str = (v: unknown): string | null =>
  typeof v === "string" && v.trim() ? v : null;
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

export type Trigger = { kind: string; threshold: number | null };
const TRIGGER: Record<string, (t: string) => string> = {
  stop_loss: (t) => `Sell if it falls ${t} from cost`,
  take_profit: (t) => `Take profit at ${t} above cost`,
  lag_spy: (t) => `Review if it trails SPY by ${t}`,
};
/** An exit trigger in words: {stop_loss, −0.2} → "Sell if it falls 20.0% from cost". */
export function triggerText(t: Trigger): string {
  const size =
    t.threshold === null ? "its threshold" : formatFrac(Math.abs(t.threshold));
  return (
    TRIGGER[t.kind] ?? ((x: string) => `${t.kind.replaceAll("_", " ")}: ${x}`)
  )(size);
}
/** The decision's stored form, "stop_loss:-0.2", back into a trigger. */
export function parseTrigger(s: string): Trigger {
  const [kind, raw] = s.split(":");
  const n = raw === undefined ? NaN : Number(raw);
  return { kind: kind ?? s, threshold: Number.isFinite(n) ? n : null };
}

/** What a turn says, read defensively: any field the role doesn't use is null or empty. */
export type TurnView = {
  size: number | null;
  /** The analyst's thesis, or the risk manager's or portfolio manager's reasons. */
  prose: string | null;
  variantView: string | null;
  concerns: string[];
  conviction: number | null;
  reviewDays: number | null;
  outcome: string | null;
  triggers: Trigger[];
  cited: string[];
};

export function turnView(t: Turn): TurnView {
  const o = t.output ?? {};
  return {
    size: num(o.size) ?? num(o.max_size),
    prose: str(o.thesis) ?? str(o.reasons),
    variantView: str(o.variant_view),
    concerns: list(o.concerns)
      .map(str)
      .filter((c): c is string => c !== null),
    conviction: num(o.conviction),
    reviewDays: num(o.review_horizon_days),
    outcome: str(o.outcome),
    triggers: list(o.exit_triggers)
      .map((x) =>
        x && typeof x === "object"
          ? {
              kind: str((x as Record<string, unknown>).kind) ?? "",
              threshold: num((x as Record<string, unknown>).threshold),
            }
          : null,
      )
      .filter((x): x is Trigger => x !== null && x.kind !== ""),
    cited: list(o.cited_claims)
      .map(str)
      .filter((c): c is string => c !== null),
  };
}

/** What a turn did, as its heading: "Proposes 6.0% of the fund", "Holds" (a review, WT-66). */
export function turnHeadline(t: Turn, nth: number, kind?: S["DebateKind"]): string {
  if (t.withheld || !t.output) return "Withheld";
  const v = turnView(t);
  const size = v.size === null ? null : formatFrac(v.size);
  if (t.agent === "analyst") {
    // The analyst's own no action (WT-64); one code forced keeps the proposal it made.
    if (t.no_action && !t.no_action.forced) return kind === "review" ? "Holds" : "Proposes no trade";
    const action = str(t.output.action);
    const verb = nth > 0 ? "Revises to" : "Proposes";
    if (action === "sell") return `${verb} selling the holding`;
    if (action === "trim") return `${verb} trimming to ${size ?? "a smaller size"}${size ? " of the fund" : ""}`;
    return `${nth > 0 ? "Revises to" : "Proposes"} ${size ?? "a position"}${size ? " of the fund" : ""}`;
  }
  if (t.agent === "risk")
    return size ? `Accepts up to ${size}` : "Gives its view";
  const verb =
    v.outcome === "reject"
      ? "Rejects"
      : v.outcome === "resize"
        ? "Resizes"
        : "Approves";
  return size && v.outcome !== "reject" ? `${verb} at ${size}` : verb;
}

export type Step =
  { kind: "turn"; turn: Turn; nth: number } | { kind: "check"; check: Check };

/**
 * Turns and mandate checks in the order they happened: the proposal's check follows the
 * analyst's first turn, a revision's check follows the revised proposal, and the decision's
 * check comes last. A check the timeline can't place still shows, at the end.
 */
export function timeline(d: Debate): Step[] {
  const turns = [...d.turns].sort((a, b) => a.order - b.order);
  const pending = [...d.checks];
  const take = (stage: S["LimitStage"]) => {
    const i = pending.findIndex((c) => c.stage === stage);
    return i < 0 ? null : pending.splice(i, 1)[0]!;
  };
  const out: Step[] = [];
  let analyst = 0;
  for (const turn of turns) {
    const nth = turn.agent === "analyst" ? analyst : 0;
    out.push({ kind: "turn", turn, nth });
    if (turn.agent === "analyst") {
      const check = take(analyst === 0 ? "proposal" : "revision");
      if (check) out.push({ kind: "check", check });
      analyst += 1;
    }
  }
  for (const check of pending) out.push({ kind: "check", check });
  return out;
}

/**
 * The size put to the decision: the portfolio manager's, and the checked size it sits within
 * (the latest proposal's size, cut to what every limit allows). You may approve at any size up
 * to the checked size; the engine checks the mandate again when you decide.
 */
export function terms(d: Debate): {
  pmSize: number | null;
  checked: number | null;
} {
  const turns = [...d.turns].sort((a, b) => a.order - b.order);
  const pm = turns.filter((t) => t.agent === "pm" && t.output).at(-1);
  const proposal = turns
    .filter((t) => t.agent === "analyst" && t.output)
    .at(-1);
  const check = d.checks.filter((c) => c.stage !== "decision").at(-1);
  const asked = proposal ? turnView(proposal).size : null;
  const checked =
    asked === null ? null : check ? Math.min(asked, check.max_size) : asked;
  const pmSize = pm ? turnView(pm).size : null;
  return {
    pmSize:
      pmSize !== null && checked !== null ? Math.min(pmSize, checked) : pmSize,
    checked,
  };
}

export const citedText = (n: number) =>
  `${formatCount(n)} sourced ${n === 1 ? "figure" : "figures"} cited`;
