// The Settings page's pure helpers (WT-51): the mandate's limits in plain words, the form that
// proposes a new version, and model spend grouped by what it was for. The ranges here mirror the
// API's own (engine/glint/contracts/fund.py); the API still decides, and its refusal is shown.

import type { components } from "./api/types";
import { formatCount, formatFrac, formatUsd, percentInput } from "./format";

type S = components["schemas"];
export type Limits = S["MandateLimits"];
export type Usage = S["UsageResponse"];

type Kind = "percent" | "fall" | "sessions" | "bps" | "usd";
export type LimitRow = { key: Exclude<keyof Limits, "allow_shorts">; label: string; hint: string; kind: Kind; group: "limit" | "cost" };

export const LIMIT_ROWS: LimitRow[] = [
  { key: "single_name_max", label: "Most in one company", hint: "of fund value", kind: "percent", group: "limit" },
  { key: "sector_max", label: "Most in one sector", hint: "of fund value", kind: "percent", group: "limit" },
  { key: "cash_floor", label: "Cash floor", hint: "of fund value, always kept", kind: "percent", group: "limit" },
  { key: "order_max_adv_fraction", label: "Largest order", hint: "of the stock's average daily trading over 3 months", kind: "percent", group: "limit" },
  { key: "daily_turnover_max", label: "Most traded in a day", hint: "of fund value", kind: "percent", group: "limit" },
  { key: "drawdown_brake", label: "Drawdown brake", hint: "fall from the fund's high that stops new positions", kind: "fall", group: "limit" },
  { key: "stale_price_max_sessions", label: "Stale price limit", hint: "no trade on a price older than this", kind: "sessions", group: "limit" },
  { key: "slippage_bps", label: "Slippage assumed", hint: "basis points on every fill", kind: "bps", group: "cost" },
  { key: "commission_per_order", label: "Commission assumed", hint: "per order", kind: "usd", group: "cost" },
];

/** A limit as the page shows it. */
export function limitText(row: LimitRow, limits: Limits): string {
  const v = limits[row.key];
  if (v === null) return "Not set";
  if (row.kind === "percent") return formatFrac(v);
  if (row.kind === "fall") return formatFrac(Math.abs(v));
  if (row.kind === "sessions") return `${formatCount(v)} ${v === 1 ? "session" : "sessions"}`;
  if (row.kind === "bps") return `${String(v)} bps`;
  return formatUsd(v);
}

/** A limit as the number typed into its field (percent fields take a percentage). */
export function limitInput(row: LimitRow, limits: Limits): string {
  const v = limits[row.key];
  if (v === null) return "";
  return row.kind === "percent" || row.kind === "fall" ? percentInput(v) : String(v);
}

export const limitUnit = (row: LimitRow): string => ({ percent: "%", fall: "%", sessions: "sessions", bps: "bps", usd: "$" })[row.kind];

function parse(row: LimitRow, text: string): number | string {
  const n = Number(text.trim());
  if (text.trim() === "" || !Number.isFinite(n)) return "Enter a number.";
  if (row.kind === "sessions") return Number.isInteger(n) && n >= 0 ? n : "Enter a whole number of sessions, 0 or more.";
  if (row.kind === "bps" || row.kind === "usd") return n >= 0 ? n : "Enter 0 or more.";
  if (row.kind === "fall") return n > 0 && n < 100 ? -n / 100 : "Enter a percentage above 0 and under 100.";
  if (row.key === "cash_floor") return n >= 0 && n < 100 ? n / 100 : "Enter a percentage from 0 to under 100.";
  if (row.key === "order_max_adv_fraction") return n > 0 ? n / 100 : "Enter a percentage above 0.";
  return n > 0 && n <= 100 ? n / 100 : "Enter a percentage above 0 and up to 100.";
}

/** The fields as typed → new limits, or what is wrong with each field. Shorts stay off (fund v1). */
export function limitsFrom(current: Limits, typed: Record<string, string>): { limits: Limits; errors: null } | { limits: null; errors: Record<string, string> } {
  const next: Limits = { ...current, allow_shorts: false };
  const errors: Record<string, string> = {};
  for (const row of LIMIT_ROWS) {
    const out = parse(row, typed[row.key] ?? limitInput(row, current));
    if (typeof out === "string") errors[row.key] = out;
    else next[row.key] = out;
  }
  return Object.keys(errors).length > 0 ? { limits: null, errors } : { limits: next, errors: null };
}

/** Whether a proposed mandate differs from the one in force. */
export const sameLimits = (a: Limits, b: Limits): boolean => LIMIT_ROWS.every((r) => a[r.key] === b[r.key]) && a.allow_shorts === b.allow_shorts;

const GROUPS: [RegExp, string][] = [
  [/^agent/, "Debates"],
  [/^research|^report/, "Reports"],
  [/^pitch/, "Pitches"],
  [/^call/, "Call reads"],
  [/^nl|^screen/, "Screens in words"],
];

/** Model spend by what it was for, largest first. A purpose this page doesn't know is "Other". */
export function spendGroups(usage: Pick<Usage, "by_purpose">): { label: string; cost: number; calls: number }[] {
  const out = new Map<string, { label: string; cost: number; calls: number }>();
  for (const p of usage.by_purpose) {
    const label = GROUPS.find(([re]) => re.test(p.purpose))?.[1] ?? "Other";
    const g = out.get(label) ?? { label, cost: 0, calls: 0 };
    out.set(label, { label, cost: g.cost + p.cost_usd, calls: g.calls + p.calls });
  }
  return [...out.values()].sort((a, b) => b.cost - a.cost);
}

/** Share of the monthly budget spent, 0 to 1. */
export const spentShare = (u: Pick<Usage, "spent_usd" | "monthly_budget_usd">): number => (u.monthly_budget_usd > 0 ? Math.min(1, Math.max(0, u.spent_usd / u.monthly_budget_usd)) : 0);
