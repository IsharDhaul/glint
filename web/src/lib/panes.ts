// The fundamentals panes under the price chart (WT-53 step 3): revenue, margin, ROIC and P/E,
// each read at a date from the build's own metric history. Pure: no chart, no network. A value is
// the one for the latest period that ended on or before the date, and it is always shown with
// that period's end, so an old value never passes for a current one. A missing value is null
// with a reason (principle 3), never a fill.

import type { components } from "./api/types";

type S = components["schemas"];
export type HistoryPoint = S["HistoryPoint"];
export type Basis = HistoryPoint["basis"];

/** The panes, in order: what each shows and the metric it is read from. */
export const PANES: { metric: string; label: string }[] = [
  { metric: "revenue_ttm", label: "Revenue" },
  { metric: "operating_margin", label: "Operating margin" },
  { metric: "roic", label: "ROIC" },
  { metric: "pe_ttm", label: "P/E" },
];

export type PaneSeries = {
  metric: string;
  /** TTM when the build has it, else fiscal year, else null with no points. */
  basis: Basis | null;
  /** Oldest first. Values may be null (the build kept the period but not its value). */
  points: { time: string; value: number | null }[];
};

/** One metric's points on one basis: TTM (quarterly, the denser), or fiscal year when TTM is empty. */
export function paneSeries(metric: string, points: HistoryPoint[]): PaneSeries {
  const by = (b: Basis) => points.filter((p) => p.basis === b).sort((x, y) => x.period_end.localeCompare(y.period_end));
  const ttm = by("ttm");
  const chosen = ttm.length > 0 ? ttm : by("fy");
  return { metric, basis: chosen[0]?.basis ?? null, points: chosen.map((p) => ({ time: p.period_end, value: p.value })) };
}

export type Reading =
  | { state: "value"; value: number; periodEnd: string; basis: Basis }
  | { state: "missing"; reason: string; periodEnd: string | null };

/**
 * The reading for a pane at `date` (ISO), or at the latest period when `date` is null.
 * `name` is the metric's name; `currentNote` is the reason the build gives for the company's
 * current value of it being null, if any (a pane with no history says why in the build's words).
 */
export function readingAt(series: PaneSeries, date: string | null, name: string, currentNote: string | null): Reading {
  if (series.points.length === 0 || series.basis === null) {
    const why = currentNote ? ` The build's note on the current value: ${currentNote}` : "";
    return { state: "missing", periodEnd: null, reason: `This build keeps no history of ${name} for this company.${why}` };
  }
  const upTo = date === null ? series.points : series.points.filter((p) => p.time <= date);
  const p = upTo.at(-1);
  if (!p) return { state: "missing", periodEnd: null, reason: `No period of ${name} ended on or before this date; the first ended ${series.points[0]!.time}.` };
  if (p.value === null) return { state: "missing", periodEnd: p.time, reason: `The build has no value of ${name} for the period that ended ${p.time}: an input was missing or the metric wasn't meaningful then.` };
  return { state: "value", value: p.value, periodEnd: p.time, basis: series.basis };
}

/**
 * The dates the keyboard steps through: every period end any pane has, inside the price chart's
 * window (a crosshair can only stand where there is a bar). Sorted, unique.
 */
export function stepStops(panes: PaneSeries[], firstBar: string | undefined, lastBar: string | undefined): string[] {
  if (!firstBar || !lastBar) return [];
  const all = new Set(panes.flatMap((p) => p.points.map((x) => x.time)).filter((t) => t >= firstBar && t <= lastBar));
  return [...all].sort();
}

/** The first bar on or after `date` (a period end on a weekend stands on the next session). */
export function barOnOrAfter(bars: { date: string }[], date: string): { date: string } | undefined {
  return bars.find((b) => b.date >= date) ?? bars.at(-1);
}

/** The next stop after `at` in `dir`, staying put at either end. `at` null is "latest", which reads the
 * newest stop: Right selects it, Left goes one before it (so the first press always shows something new). */
export function nextStop(stops: string[], at: string | null, dir: 1 | -1): string | null {
  if (stops.length === 0) return null;
  if (at === null) return dir === -1 ? (stops.at(-2) ?? stops.at(-1)!) : stops.at(-1)!;
  if (dir === 1) return stops.find((s) => s > at) ?? stops.at(-1)!;
  return [...stops].reverse().find((s) => s < at) ?? stops[0]!;
}
