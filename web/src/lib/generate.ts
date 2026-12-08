// "Generate report" (WT-53 step 2): what a written report may cost and whether it can be asked for.
// Every figure here is the server's own (/api/usage); nothing is estimated from a price list in
// the browser, and an estimate exists only when the user's own history gives one.

import type { components } from "./api/types";
import { formatUsd } from "./format";

type Usage = components["schemas"]["UsageResponse"];

/** The gateway's name for one report section's call (engine/glint/research/narrative.py). */
export const SECTION_PURPOSE = "research_section";

export type CostView = {
  spent: number;
  budget: number;
  remaining: number;
  /** The per-run cap (config/llm.yaml): a run never passes it. */
  runCap: number;
  /** Average cost of an earlier section call this month, or null with none. */
  perSection: number | null;
  /** Earlier section calls the average rests on. */
  sectionCalls: number;
  /** perSection x sections, or null when either is unknown. A guide, not a limit. */
  estimate: number | null;
};

/** `sections`: how many sections the report has (one model call each), null when no report exists yet.
 * The average counts every earlier section call, cheaper cached ones included, so a first run for a company can cost more. */
export function costView(usage: Usage, sections: number | null): CostView {
  const earlier = usage.by_purpose.find((p) => p.purpose === SECTION_PURPOSE);
  const perSection = earlier && earlier.calls > 0 ? earlier.cost_usd / earlier.calls : null;
  return {
    spent: usage.spent_usd,
    budget: usage.monthly_budget_usd,
    remaining: Math.max(0, usage.monthly_budget_usd - usage.spent_usd),
    runCap: usage.run_budget_usd,
    perSection,
    sectionCalls: earlier?.calls ?? 0,
    estimate: perSection !== null && sections !== null && sections > 0 ? perSection * sections : null,
  };
}

export type Blocker = { kind: "no_model" | "budget"; text: string };

/** Why a model run can't start, in words, or null when it can. Only a missing key or a spent
 * budget stop it: the estimate is an average and never decides on its own (see `caution`). */
export function blocker(usage: Usage): Blocker | null {
  if (!usage.model_available) {
    return { kind: "no_model", text: "No model key is set, so Glint can't write the narrative. Add ANTHROPIC_API_KEY to .env and restart the API." };
  }
  const remaining = Math.max(0, usage.monthly_budget_usd - usage.spent_usd);
  if (remaining <= 0) {
    return { kind: "budget", text: `This month's budget of ${formatUsd(usage.monthly_budget_usd)} is spent. Model calls stop at the budget; it resets next month, or raise it in config/llm.yaml.` };
  }
  return null;
}

/** A warning (not a stop) when the estimate is more than what is left of this month's budget. */
export function caution(usage: Usage, sections: number | null): string | null {
  const c = costView(usage, sections);
  if (c.estimate === null || c.estimate <= c.remaining) return null;
  return `A report would cost about ${formatUsd(c.estimate)} and ${formatUsd(c.remaining)} of this month's budget is left. The run stops at the budget, so it may end with some sections plain.`;
}

/** What spending changed by across a run: the cost of that run, from the meter's own totals. */
export const spentDuring = (before: Usage | undefined, after: Usage | undefined): number | null =>
  before && after && after.spent_usd >= before.spent_usd ? after.spent_usd - before.spent_usd : null;
