// The Saved page's pure helpers (WT-51): a screen's run history as a trail, who joined and who
// left between runs, and one plain sentence for why. Membership comes from the runs' own ticker
// lists and reasons from the API's diff; nothing here decides who passes.

import type { components } from "./api/types";
import { formatCount, formatMetric, formatValue } from "./format";
import { describeNode } from "./screen/describe";
import type { MetricDefinition, Screen } from "./screen/types";

type S = components["schemas"];
export type SavedScreen = S["SavedScreen"];
export type Run = S["ScreenRunSummary"];
export type Diff = S["ScreenRunDiff"];
export type DiffEntry = S["DiffEntry"];
export type Watchlist = S["Watchlist"];

/** One marker on the trail: a run, and who joined and left since the run before it. */
export type TrailStep = { run: Run; joined: string[]; left: string[]; first: boolean };

/** Runs newest first, each compared with the one before it. The oldest is the first run. */
export function trail(runs: readonly Run[]): TrailStep[] {
  return runs.map((run, i) => {
    const before = runs[i + 1];
    if (!before) return { run, joined: [], left: [], first: true };
    const now = new Set(run.tickers);
    const then = new Set(before.tickers);
    return { run, joined: run.tickers.filter((t) => !then.has(t)), left: before.tickers.filter((t) => !now.has(t)), first: false };
  });
}

/** "+3 −1 since the last build", from the two newest runs. Null when there is nothing to compare. */
export function change(runs: readonly Run[]): { joined: number; left: number } | null {
  const [step] = trail(runs.slice(0, 2));
  return !step || step.first ? null : { joined: step.joined.length, left: step.left.length };
}

/** A saved screen's filters in a line: "ROIC ≥ 15.0%, Gross margin ≥ 40.0%, …". */
export function filterLine(screen: Screen, defs: Map<string, MetricDefinition>): string {
  const nodes = screen.filters?.children ?? [];
  return nodes.length === 0 ? "No filters: the whole universe" : nodes.map((n) => describeNode(n, defs)).join(", ");
}

const shown = (def: MetricDefinition | undefined, v: unknown): string | null => {
  if (v === null || v === undefined || Array.isArray(v)) return null;
  if (typeof v !== "number" && typeof v !== "boolean" && typeof v !== "string") return null;
  return def ? formatMetric(def, v) : formatValue("text", v);
};

/**
 * Why one company joined or left, in a sentence, from the filter the API says is responsible:
 * "SYN0014 left: Revenue CAGR (3y) went from 9.0% to 5.1%. The filter is Revenue CAGR (3y) ≥ 8.0%."
 */
export function reason(entry: DiffEntry, direction: "joined" | "left", defs: Map<string, MetricDefinition>): string {
  const head = `${entry.ticker} ${direction}`;
  const c = entry.changes[0];
  if (!c) return entry.note ? `${head}: ${entry.note}` : `${head}.`;
  const def = defs.get(c.metric);
  const name = def?.name ?? c.metric.replaceAll("_", " ");
  const before = shown(def, c.before?.value);
  const after = shown(def, c.after?.value);
  const moved = before !== null && after !== null ? `${name} went from ${before} to ${after}` : after !== null ? `${name} is now ${after}` : before !== null ? `${name} was ${before} and has no value now` : `${name} changed`;
  const more = entry.changes.length > 1 ? ` ${formatCount(entry.changes.length - 1)} more ${entry.changes.length === 2 ? "filter" : "filters"} changed too.` : "";
  return `${head}: ${moved}. The filter is ${c.label}.${more}`;
}

/** Every reason for the latest run, joiners first. */
export function reasons(diff: Diff, defs: Map<string, MetricDefinition>): string[] {
  return [...diff.entered.map((e) => reason(e, "joined", defs)), ...diff.left.map((e) => reason(e, "left", defs))];
}
