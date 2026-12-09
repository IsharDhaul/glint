// The research report's constellation (docs/design/DUNE.md, WT-62 step 2): revenue by fiscal year
// as stars. One star per fiscal year, left to right; height is revenue; a bigger star is a faster
// year. Everything here is pure: the API's history points in, positions out. No number is made
// here: revenue and growth are the API's (`/api/companies/{ticker}/history`), only placed.

import { scaleLinear, scalePoint } from "@visx/scale";
import type { components } from "@/lib/api/types";

type HistoryPoint = components["schemas"]["HistoryPoint"];

/** One fiscal year as the API gives it. */
export interface FiscalYear {
  /** The day the fiscal year ended (ISO date). */
  periodEnd: string;
  /** "FY2025": the calendar year the fiscal year ended in, as the report's own lists label it. */
  label: string;
  /** Revenue for the fiscal year, in dollars. */
  revenue: number;
  /** Revenue growth on the fiscal year before, as a fraction; null where the build has no figure. */
  growth: number | null;
}

/** A fiscal year placed in the drawing. */
export interface Star extends FiscalYear {
  x: number;
  y: number;
  /** Half the star's width: the distance from its centre to a point. */
  arm: number;
  latest: boolean;
}

/** The drawing's own units (an SVG viewBox). The stars keep clear of the edge and of the labels. */
export const BOX = { width: 300, height: 300, left: 26, right: 26, top: 36, bottom: 42 } as const;
/** A star's arm, from a year that did not grow to the fastest year drawn. */
export const ARM = { min: 4.5, max: 11.5 } as const;
/** The build keeps at most ten fiscal years of history (engine/glint/metrics/history.py). */
export const MAX_YEARS = 10;

const finite = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

/**
 * Join the API's revenue and growth histories into fiscal years, oldest first. Only fiscal-year
 * points are used; a year with no revenue figure is left out (a gap, never a fill); growth is
 * matched by the same period end and is null where the build has none.
 */
export function fiscalYears(revenue: readonly HistoryPoint[], growth: readonly HistoryPoint[]): FiscalYear[] {
  const growthAt = new Map(growth.filter((p) => p.basis === "fy" && finite(p.value)).map((p) => [p.period_end, p.value as number]));
  return revenue
    .filter((p) => p.basis === "fy" && finite(p.value))
    .sort((a, b) => a.period_end.localeCompare(b.period_end))
    .slice(-MAX_YEARS)
    .map((p) => ({
      periodEnd: p.period_end,
      label: `FY${p.period_end.slice(0, 4)}`,
      revenue: p.value as number,
      growth: growthAt.get(p.period_end) ?? null,
    }));
}

/**
 * Place the years. x: evenly spaced, oldest at the left. y: revenue on a scale that starts at
 * zero, so a star twice as high is twice the revenue. arm: growth from zero to the fastest year
 * drawn; a year that shrank, stood still or has no growth figure gets the smallest star.
 */
export function constellation(years: readonly FiscalYear[], box: typeof BOX = BOX): Star[] {
  if (years.length === 0) return [];
  const revenues = years.map((y) => y.revenue);
  const top = Math.max(...revenues);
  const fastest = Math.max(0, ...years.map((y) => y.growth ?? 0));
  const x = scalePoint<string>({ domain: years.map((y) => y.periodEnd), range: [box.left, box.width - box.right] });
  const y = scaleLinear<number>({ domain: [Math.min(0, ...revenues), top > 0 ? top : 1], range: [box.height - box.bottom, box.top] });
  const arm = scaleLinear<number>({ domain: [0, fastest > 0 ? fastest : 1], range: [ARM.min, ARM.max], clamp: true });
  return years.map((year, i) => ({
    ...year,
    x: x(year.periodEnd) ?? box.width / 2,
    y: y(year.revenue),
    arm: fastest > 0 && year.growth !== null ? arm(year.growth) : ARM.min,
    latest: i === years.length - 1,
  }));
}

const r1 = (n: number) => Math.round(n * 10) / 10;

/** A four-pointed star centred on (x, y): four points `arm` from the centre, sides drawn in. */
export function starPath(x: number, y: number, arm: number): string {
  const k = arm / 6;
  const p = (dx: number, dy: number) => `${r1(x + dx)} ${r1(y + dy)}`;
  return `M${p(0, -arm)}Q${p(k, -k)} ${p(arm, 0)}Q${p(k, k)} ${p(0, arm)}Q${p(-k, k)} ${p(-arm, 0)}Q${p(-k, -k)} ${p(0, -arm)}Z`;
}

/** A faint star of the field behind the drawing. Decoration: it stands for nothing. */
export interface FieldDot {
  x: number;
  y: number;
  r: number;
  opacity: number;
}

/** The field behind the stars: the same dots on every render and every machine (a seeded generator). */
export function fieldDots(count: number, seed: number, box: Pick<typeof BOX, "width" | "height"> = BOX): FieldDot[] {
  let s = seed >>> 0;
  const next = () => {
    // mulberry32
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return Array.from({ length: count }, () => ({
    x: r1(next() * box.width),
    y: r1(next() * box.height),
    r: [0.6, 0.85, 1.1][Math.floor(next() * 3)] ?? 0.6,
    opacity: Math.round((0.18 + next() * 0.4) * 100) / 100,
  }));
}
