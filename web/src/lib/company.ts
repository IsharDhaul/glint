import { formatBool, formatCount, formatMetric, formatUsd, formatValue, type Unit } from "./format";
import type { components } from "./api/types";
import type { MetricDefinition } from "./screen/types";

type HistoryPoint = components["schemas"]["HistoryPoint"];

/**
 * Flag-evidence keys that aren't registry metric ids (engine/glint/flags/engine.py): their unit
 * and their name. `fy0` is the latest fiscal year, `fy1` the one before (metrics/inputs.py).
 */
const EVIDENCE_UNITS: Record<string, Unit> = {
  avg_dollar_volume_recent: "usd", // from prices: always dollars
  market_cap_to_adv: "frac",
  dso_change_yoy: "frac",
  inventory_minus_revenue_growth: "pp",
  change: "frac",
};
/** Amounts read from the filings: in the company's reporting currency, which may not be USD. */
const FILED_AMOUNTS = new Set(["equity_mrq", "cfo_fy0", "cfo_fy1", "net_income_fy0", "net_income_fy1", "value", "first_filed_value"]);
const EVIDENCE_NAMES: Record<string, string> = {
  avg_dollar_volume_recent: "Average daily dollar volume, recent sessions",
  adv_sessions: "Sessions in that average",
  market_cap_to_adv: "Market cap as a share of a day's dollar volume",
  shares_as_of: "Share count as of",
  price_as_of: "Price as of",
  dso_change_yoy: "Days sales outstanding, change in a year",
  inventory_minus_revenue_growth: "Inventory growth minus revenue growth",
  equity_mrq: "Shareholders' equity, latest quarter",
  cfo_fy0: "Operating cash flow, latest fiscal year",
  cfo_fy1: "Operating cash flow, fiscal year before",
  net_income_fy0: "Net income, latest fiscal year",
  net_income_fy1: "Net income, fiscal year before",
  last_annual_date: "Last annual report",
  nt_filing_12m: "Late-filing notice in the last 12 months",
  fy_end_changed: "Fiscal year-end changed",
  line_item: "Line item",
  period_end: "Period end",
  value: "Value as filed now",
  first_filed_value: "Value as first filed",
  change: "Change since first filed",
};

/**
 * One flag-evidence value as text. Keys that are registry metric ids format with the metric's
 * unit; other numbers as counts (integers) or 2 dp; strings and booleans as themselves.
 */
export function formatEvidence(key: string, value: unknown, metrics: Map<string, MetricDefinition>, currency: string | null = null): string {
  if (FILED_AMOUNTS.has(key) && typeof value === "number") return filedAmount(value, currency);
  const unit = EVIDENCE_UNITS[key];
  if (unit && typeof value === "number") return formatValue(unit, value);
  const def = metrics.get(key);
  if (def && (typeof value === "number" || typeof value === "boolean" || typeof value === "string")) return formatMetric(def, value);
  if (typeof value === "number") return Number.isInteger(value) ? formatCount(value) : formatValue("score", value);
  if (typeof value === "boolean") return formatBool(value);
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "—";
  return JSON.stringify(value);
}

/** A filed amount: dollars for USD filers; otherwise the same scale with the ISO code, never "$". */
function filedAmount(v: number, currency: string | null): string {
  const usd = formatUsd(v);
  if (currency === "USD") return usd;
  return `${usd.replace("$", "")} ${currency ?? "(currency not stated)"}`;
}

/** The flag's own name for a non-metric evidence key, if it has one (also used for research claims). */
export const evidenceName = (key: string): string | undefined => EVIDENCE_NAMES[key];

/** Readable evidence key: the metric's name, else the flag's own name for it, else the key with spaces. */
export function evidenceLabel(key: string, metrics: Map<string, MetricDefinition>): string {
  return metrics.get(key)?.name ?? EVIDENCE_NAMES[key] ?? key.replace(/_/g, " ");
}

/** Only real EDGAR archive URLs become links (mock and malformed ones stay plain text). */
export function sourceHref(url: string): string | null {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && u.hostname === "www.sec.gov" && u.pathname.startsWith("/Archives/edgar/data/") ? u.href : null;
  } catch {
    return null;
  }
}

/** A sparkline series: points of one basis, oldest first. */
export function series(points: HistoryPoint[] | undefined, basis: HistoryPoint["basis"]): HistoryPoint[] {
  return (points ?? []).filter((p) => p.basis === basis).sort((a, b) => a.period_end.localeCompare(b.period_end));
}
