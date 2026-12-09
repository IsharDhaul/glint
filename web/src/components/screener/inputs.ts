// One metric's inputs as the explain route gives them (`GET /api/companies/{ticker}/metrics/{metric}/explain`,
// WT-55): per input, what it is, its value, its period and where it came from. Pure; it formats and
// never computes (principle 10). The route's own words decide the rest: a null `inputs` carries
// `inputs_note`, which the drawer shows as it is.

import type { components } from "@/lib/api/types";
import { sourceHref } from "@/lib/company";
import { formatBool, formatCount, formatDate, formatMetric, formatPrice, formatScore, formatUsd } from "@/lib/format";
import { isGroup, type Condition, type Group, type MetricDefinition, type Screen } from "@/lib/screen/types";

type S = components["schemas"];
export type MetricInput = S["MetricInput"];
export type SourceFiling = S["SourceFiling"];

export type InputLine = {
  label: string;
  /** null: the input has no value (see `note`). */
  value: string | null;
  /** "TTM, 2025-10-01 to 2026-09-30", "FY, at 2026-09-30", "Close on 2026-12-08", or null. */
  period: string | null;
  /** Where it came from, in words: the tag and form, a close, or another metric. */
  source: string;
  tag: string | null;
  accession: string | null;
  /** An EDGAR link for the accession, only when the company's sources list has a real one. */
  href: string | null;
  derived: boolean;
  note: S["CellNote"] | null;
};

/**
 * An input's value with its unit, every number through format.ts: dollars for USD, a price for
 * USD per share, another currency by its code (a filer reporting in CNY), the metric's own unit
 * for a metric input, and two decimals with the unit otherwise.
 */
export function inputValue(i: MetricInput, defs: Map<string, MetricDefinition>): string | null {
  const v = i.value;
  if (v === null) return null;
  if (typeof v === "boolean") return formatBool(v);
  if (typeof v === "string") return v;
  const def = i.metric_id ? defs.get(i.metric_id) : undefined;
  if (def) return formatMetric(def, v);
  if (i.source === "price") return formatPrice(v);
  const unit = i.unit;
  if (unit === "USD") return formatUsd(v);
  if (unit === "USD/shares") return `${formatPrice(v)} a share`;
  if (unit === "shares") return `${formatCount(v)} shares`;
  if (unit && /^[A-Z]{3}$/.test(unit)) return `${formatUsd(v).replace("$", "")} ${unit}`;
  const perShare = unit?.match(/^([A-Z]{3})\/shares$/);
  if (perShare) return `${formatPrice(v).replace("$", "")} ${perShare[1]} a share`;
  return unit ? `${formatScore(v)} ${unit}` : formatScore(v);
}

function inputPeriod(i: MetricInput): string | null {
  if (i.source === "price") return i.period_end ? `Close on ${formatDate(i.period_end)}` : null;
  if (!i.period_end) return null;
  const basis = i.basis ? `${i.basis.toUpperCase()}, ` : "";
  return i.period_start ? `${basis}${formatDate(i.period_start)} to ${formatDate(i.period_end)}` : `${basis}at ${formatDate(i.period_end)}`;
}

function inputSource(i: MetricInput, defs: Map<string, MetricDefinition>, form: string | null): string {
  switch (i.source) {
    case "price":
      return i.ticker ? `${i.ticker}'s close (market price)` : "A close (market price)";
    case "metric":
      return i.metric_id ? `The metric ${defs.get(i.metric_id)?.name ?? i.metric_id}` : "Another metric";
    case "average":
      return "An average of filed values";
    case "filing": {
      const what = i.derived ? "Built from other line items" : i.tag ? "XBRL tag" : "Summed from quarters";
      return form ? `${what}, ${form}` : what;
    }
  }
}

/** Every input as plain lines, in the route's order. */
export function inputLines(inputs: readonly MetricInput[], defs: Map<string, MetricDefinition>, sources: readonly SourceFiling[]): InputLine[] {
  const byAccn = new Map(sources.map((s) => [s.accn, s]));
  return inputs.map((i) => {
    const filing = i.accession ? byAccn.get(i.accession) : undefined;
    return {
      label: i.line_item ?? i.label,
      value: inputValue(i, defs),
      period: inputPeriod(i),
      source: inputSource(i, defs, filing?.form ?? null),
      tag: i.tag,
      accession: i.accession,
      href: filing ? sourceHref(filing.url) : null,
      derived: i.derived,
      note: i.note,
    };
  });
}

/** The figures to offer: the screen's own metrics (filters, then ranking), then the key figures, at most `max`. */
export function figuresFor(screen: Screen | null, keyMetrics: readonly string[], max = 8): string[] {
  const ids = new Set<string>();
  const walk = (n: Condition | Group) => (isGroup(n) ? (n.children ?? []).forEach(walk) : ids.add(n.metric));
  (screen?.filters?.children ?? []).forEach(walk);
  for (const f of screen?.rank?.factors ?? []) ids.add(f.metric);
  for (const id of keyMetrics) ids.add(id);
  return [...ids].slice(0, max);
}
