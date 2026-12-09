// The fund page's pure helpers (WT-48): mandate gauges from positions, and one plain sentence per
// ledger event. The gauges only add up weights the API already states; they decide nothing. Cash's
// share of the fund is the API's `cash_weight` (WT-55), never cash ÷ NAV worked out here.

import type { components } from "./api/types";
import { formatCount, formatDate, formatFrac, formatPrice, formatRate, formatUsd } from "./format";

type S = components["schemas"];
export type Position = S["Position"];
export type LedgerEvent = S["LedgerEvent"];
export type Limits = S["MandateLimits"];
export type Summary = S["FundSummary"];

export type Gauge = {
  id: "single_name" | "sector" | "cash" | "drawdown";
  label: string;
  /** What is measured, e.g. "SYN0003" or "Health Care". */
  subject: string | null;
  value: number | null;
  limit: number;
  /** "max": the value must stay at or under the limit. "min": at or over it. */
  kind: "max" | "min";
  /** How full the bar is, 0..1 (the share of the room to the limit that is used). */
  used: number | null;
  breached: boolean;
};

/** The four limits a person watches, measured from the fund's own positions and summary. */
export function gauges(positions: readonly Position[], summary: Summary | null, limits: Limits): Gauge[] {
  const held = positions.filter((p) => p.weight !== null);
  const top = held.reduce<Position | null>((a, p) => (a === null || p.weight! > a.weight! ? p : a), null);
  const sectors = new Map<string, number>();
  for (const p of held) sectors.set(p.sector ?? "Unclassified", (sectors.get(p.sector ?? "Unclassified") ?? 0) + p.weight!);
  const topSector = [...sectors.entries()].reduce<[string, number] | null>((a, e) => (a === null || e[1] > a[1] ? e : a), null);
  const cash = summary?.cash_weight ?? null;
  const drawdown = summary?.drawdown ?? null;
  const max = (v: number | null, limit: number) => (v === null || limit <= 0 ? null : Math.min(1, Math.max(0, v / limit)));
  return [
    { id: "single_name", label: "Largest position", subject: top?.ticker ?? null, value: top?.weight ?? null, limit: limits.single_name_max, kind: "max", used: max(top?.weight ?? null, limits.single_name_max), breached: (top?.weight ?? 0) > limits.single_name_max },
    { id: "sector", label: "Largest sector", subject: topSector?.[0] ?? null, value: topSector?.[1] ?? null, limit: limits.sector_max, kind: "max", used: max(topSector?.[1] ?? null, limits.sector_max), breached: (topSector?.[1] ?? 0) > limits.sector_max },
    { id: "cash", label: "Cash", subject: null, value: cash, limit: limits.cash_floor, kind: "min", used: cash === null ? null : Math.min(1, Math.max(0, cash)), breached: cash !== null && cash < limits.cash_floor },
    // Drawdown and the brake are both negative: −5% against a −15% brake uses a third of the room.
    { id: "drawdown", label: "Drawdown", subject: null, value: drawdown, limit: limits.drawdown_brake, kind: "max", used: drawdown === null || limits.drawdown_brake >= 0 ? null : Math.min(1, Math.max(0, drawdown / limits.drawdown_brake)), breached: drawdown !== null && drawdown <= limits.drawdown_brake },
  ];
}

/** A gauge said in words: "14.4% of a 15.0% limit", "42.1%, floor 5.0%". */
export function gaugeText(g: Gauge): string {
  if (g.value === null) return "No value yet";
  if (g.kind === "min") return `${formatFrac(g.value)}, floor ${formatFrac(g.limit)}`;
  return g.id === "drawdown" ? `${formatFrac(g.value)}, brake at ${formatFrac(g.limit)}` : `${formatFrac(g.value)} of a ${formatFrac(g.limit)} limit`;
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);

const TYPE_LABEL: Record<string, string> = { fund_init: "Fund started", mandate_version: "Mandate", order: "Order", fill: "Fill", nav: "Value", decision: "Decision", review: "Review", brake: "Brake" };
export const eventLabel = (e: LedgerEvent): string => TYPE_LABEL[e.event_type] ?? e.event_type.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

/** One plain sentence for a ledger event, from its payload. Unknown shapes say only what kind of record it is. */
export function eventSentence(e: LedgerEvent): string {
  const p = e.payload;
  const qty = num(p.quantity);
  const ticker = str(p.ticker);
  const side = str(p.side);
  switch (e.event_type) {
    case "fund_init": {
      const capital = num(p.starting_capital);
      return `Started with ${capital === null ? "its starting capital" : formatUsd(capital)}${p.paper_only === true ? ", paper money only" : ""}.`;
    }
    case "mandate_version":
      return `Mandate version ${num(p.version) === null ? "" : formatCount(num(p.version)!)} set.`.replace("  ", " ");
    case "order":
      if (qty !== null && ticker && side) return `${side === "buy" ? "Buy" : "Sell"} ${formatCount(qty)} ${ticker}${str(p.fills_at_close_of) ? `, to fill at the close of ${formatDate(str(p.fills_at_close_of))}` : ""}.`;
      break;
    case "fill": {
      const price = num(p.price);
      const bps = num(p.slippage_bps);
      if (qty !== null && ticker && side && price !== null) return `${side === "buy" ? "Bought" : "Sold"} ${formatCount(qty)} ${ticker} at ${formatPrice(price)}${num(p.close) !== null ? ` (close ${formatPrice(num(p.close)!)}${bps !== null ? `, ${formatRate(bps)} bps slippage` : ""})` : ""}.`;
      break;
    }
    case "nav": {
      const nav = num(p.nav);
      const dd = num(p.drawdown);
      if (nav !== null) return `Fund value ${formatUsd(nav)}${dd !== null ? `, drawdown ${formatFrac(dd)}` : ""}${p.brake_engaged === true ? ". Drawdown brake engaged" : ""}.`;
      break;
    }
  }
  const reason = str(p.reason) ?? str(p.status);
  return reason ? `${eventLabel(e)}: ${reason}` : `${eventLabel(e)} recorded${e.ref_kind ? ` (${e.ref_kind.replaceAll("_", " ")})` : ""}.`;
}
