// The research report's pure helpers (WT-45): naming a claim, saying where it came from, and
// grouping a section's claims for reading. Values are never changed here, only labelled.

import type { components } from "./api/types";
import { evidenceName } from "./company";
import { formatCount, formatDate, formatPrice, formatValue } from "./format";

type S = components["schemas"];
export type Report = S["ResearchReport"];
export type Claim = S["Claim"];
export type Section = S["ReportSection"];
// `tier` is the registry's: "price" when a metric uses the market price.
type Names = ReadonlyMap<string, { name: string; tier?: string }>;

const BASIS: Record<string, string> = { ttm: "trailing twelve months", fy: "fiscal year", mrq: "latest quarter", q: "quarter", daily: "daily close", mixed: "price and filings" };
// `mixed` combines bases (contracts PeriodBasis): price × filings for a price metric, otherwise a
// trailing-twelve-month flow with a balance (ROIC, ROE, net debt / EBITDA, DSO, accruals).
const MIXED_NO_PRICE = "twelve-month flows and the balance sheet";
// The engine's own words for the line items a report cites (research/digest.py LINE_ITEMS).
const LINE_ITEM: Record<string, string> = {
  revenue: "Revenue",
  gross_profit: "Gross profit",
  operating_income: "Operating income",
  net_income: "Net income",
  cfo: "Operating cash flow",
  capex: "Capital expenditure",
  fcf: "Free cash flow",
  sbc: "Stock-based compensation",
  buybacks: "Buybacks",
  dividends_paid: "Dividends paid",
  cash: "Cash",
  st_investments: "Short-term investments",
  total_debt: "Total debt",
  equity: "Shareholders' equity",
  total_assets: "Total assets",
};
const LINE_BASIS: Record<string, string> = { ttm: "TTM", mrq: "latest quarter", fy: "fiscal year" };
const COMPS_PART: Record<string, string> = { company: "this company", median: "peer median", percentile: "percentile among peers" };
const DCF_ASSUMPTION: Record<string, string> = { growth: "Growth", discount_rate: "Discount rate", terminal_growth: "Terminal growth", years: "Years" };
const DCF_RESULT: Record<string, string> = { value_per_share: "DCF value per share", terminal_share: "DCF: terminal value's share of the total", implied_growth: "DCF: growth the price implies" };
const SOURCE_KIND: Record<S["ClaimSource"], string> = { metric: "Glint metric", line_item: "Filing line item", price: "Market price (tier 2)", valuation: "Valuation calculation", filing_text: "Filing text" };

const metricName = (id: string, names: Names) => names.get(id)?.name ?? id.replaceAll("_", " ");

/** What a claim is, in words: "Gross margin", "Revenue (TTM), fiscal year to 2021-12-04", "P/E, peer median". */
export function claimLabel(c: Claim, names: Names): string {
  const [kind, a, b, d] = c.key.split(".");
  if (kind === "metric" && a) return metricName(a, names);
  if (kind === "history" && a) return `${metricName(a, names)}, ${BASIS[b ?? ""] ?? b} to ${formatDate(d ?? c.period_end)}`;
  if (kind === "comps" && a) return `${metricName(a, names)}, ${COMPS_PART[b ?? ""] ?? b}`;
  if (kind === "dcf" && a === "assumption") return `DCF assumption: ${(DCF_ASSUMPTION[b ?? ""] ?? b ?? "").toLowerCase()}`;
  if (kind === "dcf" && a === "input" && b) return `DCF input: ${metricName(b, names).toLowerCase()}`;
  if (kind === "dcf" && a && !b) return DCF_RESULT[a] ?? `DCF ${a.replaceAll("_", " ")}`;
  if (kind === "dcf" && b) return `DCF ${a ?? ""}: ${b.replaceAll("_", " ")}`;
  if (kind === "flag" && a) return `Flag evidence (${a.replaceAll("_", " ")}): ${names.get(b ?? "")?.name ?? evidenceName(b ?? "") ?? (b ?? "").replaceAll("_", " ")}`;
  if (kind === "line" && a) return `${LINE_ITEM[a] ?? a.replaceAll("_", " ")} (${LINE_BASIS[b ?? ""] ?? b})`;
  // A percentage quoted in the annual report's passage on major customers. The passage may be
  // about revenue or receivables, and a threshold ("10% or more") is quoted too: say no more.
  if (kind === "filing" && a === "customer") return "Percentage in the annual report's passage on major customers";
  if (kind === "catalyst" && a === "next_filing") return "Days to the next filing deadline";
  return c.key;
}

/** A claim's value in its own unit. A count of years is a count, not a score. */
export function claimValue(c: Claim): string {
  if (c.key === "dcf.assumption.years") return `${formatCount(c.value)} years`;
  // A share count is a count (not currency, no decimals); a per-share figure is a price, not "$3.67K".
  if (c.key === "dcf.input.diluted_shares") return formatCount(c.value);
  if (c.key === "dcf.value_per_share" || c.key === "dcf.input.price") return formatPrice(c.value);
  return formatValue(c.unit, c.value);
}

/** The metric a claim is about, if any: `metric.<id>`, `comps.<id>.<part>`, `flag.<flag>.<id>`. */
function claimMetric(c: Claim): string | null {
  const [kind, a, b] = c.key.split(".");
  if ((kind === "metric" || kind === "comps") && a) return a;
  if (kind === "flag" && b) return b;
  return null;
}

/** A claim's basis in words. `mixed` says "price and filings" only when a price is involved. */
function basisText(c: Claim, names?: Names): string | null {
  if (!c.basis) return null;
  if (c.basis !== "mixed") return BASIS[c.basis] ?? null; // `build` (a figure computed for this build) says nothing more
  if (c.source_kind === "price" || c.source_kind === "valuation") return BASIS.mixed!;
  const id = claimMetric(c);
  const tier = id ? names?.get(id)?.tier : undefined;
  if (tier === undefined) return "mixed periods"; // no registry to ask: claim no more than that
  return tier === "price" ? BASIS.mixed! : MIXED_NO_PRICE;
}

/** Where a claim's figure comes from, as one line: kind, basis, period, filing. */
export function claimSource(c: Claim, names?: Names): string {
  const parts = [SOURCE_KIND[c.source_kind], basisText(c, names), c.period_end ? `as of ${formatDate(c.period_end)}` : null, c.filed ? `filed ${formatDate(c.filed)}` : null];
  return parts.filter(Boolean).join(", ");
}

export const isAssumption = (c: Claim) => c.key.startsWith("dcf.assumption.");

/** A section's claims in report order, with fiscal-year history pulled out per metric (oldest first). */
export function sectionClaims(section: Section, report: Report): { figures: Claim[]; history: { metric: string; points: Claim[] }[] } {
  const byId = new Map(report.claims.map((c) => [c.id, c]));
  const claims = section.claim_ids.map((id) => byId.get(id)).filter((c): c is Claim => c !== undefined);
  const figures: Claim[] = [];
  const series = new Map<string, Claim[]>();
  for (const c of claims) {
    const [kind, metric] = c.key.split(".");
    if (kind === "history" && metric) series.set(metric, [...(series.get(metric) ?? []), c]);
    else figures.push(c);
  }
  const history = [...series.entries()].map(([metric, points]) => ({ metric, points: [...points].sort((x, y) => (x.period_end ?? "").localeCompare(y.period_end ?? "")) }));
  return { figures, history };
}

/** The figure for a metric anywhere in the report (the key figures at the top). */
export const metricClaim = (report: Report, id: string): Claim | null => report.claims.find((c) => c.key === `metric.${id}`) ?? null;

/** Fiscal-year revenue, oldest first (the growth rings). */
export function revenueYears(report: Report): Claim[] {
  return report.claims.filter((c) => c.key.startsWith("history.revenue_ttm.fy.")).sort((x, y) => (x.period_end ?? "").localeCompare(y.period_end ?? ""));
}
