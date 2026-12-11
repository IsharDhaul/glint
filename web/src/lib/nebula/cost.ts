// The line under Nebula's composer (WT-72 step 4): what a reply costs, said before sending. Every
// figure is the server's own: the cap and the month's spend from /api/usage (the meter WT-53's
// Generate report reads, through lib/generate.ts), and the average from the replies' own totals,
// which each stored reply carries (model, cost). Nothing is priced from a list in the browser.

import type { components } from "@/lib/api/types";
import { formatCount, formatUsd } from "@/lib/format";
import { costView } from "@/lib/generate";
import type { Item } from "./chat";

type Usage = components["schemas"]["UsageResponse"];

/** One finished reply's totals: the model it ran on and what it cost (the item that ends it). */
export type ReplyCost = { id: string; model: string; cost: number; at: string };

export type CostLine =
  | { kind: "no_key" | "budget"; text: string }
  | { kind: "estimate"; text: string; estimate: number; replies: number }
  | { kind: "cap"; text: string; cap: number };

/** The totals of every finished reply among the items that ran a model: an answer or a plain view
 * with a cost above zero. A reply stopped before any call (no key, the budget spent) cost nothing
 * because no model ran, and would only pull the average down. */
export function replyCosts(items: readonly Item[]): ReplyCost[] {
  return items.flatMap((it) => ((it.answer || it.plain) && it.model && typeof it.cost_usd === "number" && it.cost_usd > 0 ? [{ id: it.id, model: it.model, cost: it.cost_usd, at: it.created_at }] : []));
}

/**
 * What a reply with `model` costs. With no key or the month's budget spent, it says Nebula can't
 * answer (the free path is then the answer). Otherwise the average of this month's replies on that
 * model among the chats the page has read (the open one and the newest few), said as exactly that;
 * with none, the cap one reply stops at (CHAT.md C12).
 */
export function costLine({ usage, modelAvailable, model, modelName, history }: { usage: Usage; modelAvailable: boolean; model: string; modelName: string; history: readonly ReplyCost[] }): CostLine {
  if (!modelAvailable || !usage.model_available) return { kind: "no_key", text: "No model key is set, so Nebula can’t answer here. Set ANTHROPIC_API_KEY and restart the API. The free path below costs nothing." };
  const c = costView(usage, null);
  if (c.remaining <= 0) return { kind: "budget", text: `This month’s model budget of ${formatUsd(c.budget)} is spent, so Nebula can’t answer until it resets. The free path below costs nothing.` };
  const month = usage.month.slice(0, 7);
  const same = history.filter((h) => h.model === model && h.at.slice(0, 7) === month);
  // One reply counted once, however many times its chat was read.
  const unique = [...new Map(same.map((h) => [h.id, h])).values()];
  if (unique.length > 0) {
    const estimate = unique.reduce((s, h) => s + h.cost, 0) / unique.length;
    const n = unique.length;
    return { kind: "estimate", estimate, replies: n, text: `About ${formatUsd(estimate)} a reply with ${modelName}: the average of its ${n === 1 ? "one reply" : `${formatCount(n)} replies`} in your recent chats this month.` };
  }
  return { kind: "cap", cap: c.runCap, text: `No reply with ${modelName} in your recent chats this month to average. A reply stops at ${formatUsd(c.runCap)}, the cap on one reply.` };
}
