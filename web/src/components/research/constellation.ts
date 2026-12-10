// The research report's constellation (docs/design/DUNE.md, WT-62 step 2): revenue by fiscal year
// as stars. One star per fiscal year, left to right; height is revenue; a bigger star is a faster
// year. Everything here is pure: the API's history points in, positions out. No number is made
// here: revenue and growth are the API's (`/api/companies/{ticker}/history`), only placed. A year
// is named by the day it ended, which is what the API gives: a fiscal-year label ("FY2025") would
// be a guess (a year that ends in February 2025 is most filers' fiscal 2024, and a 52-week filer
// can end two years inside one calendar year).

import { scaleLinear, scalePoint } from "@visx/scale";
import type { components } from "@/lib/api/types";

type HistoryPoint = components["schemas"]["HistoryPoint"];

/** One fiscal year as the API gives it. */
export interface FiscalYear {
  /** The day the fiscal year ended (ISO date). It is the year's name and its key. */
  periodEnd: string;
  /** Revenue for the fiscal year, in dollars; null where the build has the year but no figure. */
  revenue: number | null;
  /** Revenue growth on the fiscal year before, as a fraction; null where the build has no figure. */
  growth: number | null;
}

/** A fiscal year placed in the drawing. */
export interface Star extends FiscalYear {
  x: number;
  /** Null for a year with no revenue figure: it keeps its place along the bottom and has no star. */
  y: number | null;
  /** Half the star's width: the distance from its centre to a point. */
  arm: number;
  /** The last year that has a star. */
  latest: boolean;
}

/** A star that is drawn: its revenue and its height are known. */
export type DrawnStar = Star & { revenue: number; y: number };

/** The drawing's own units (an SVG viewBox). The stars keep clear of the edge and of the labels. */
export const BOX = { width: 300, height: 300, left: 26, right: 26, top: 36, bottom: 42 } as const;
/** A star's arm, from a year that did not grow to the fastest year drawn. */
export const ARM = { min: 4.5, max: 11.5 } as const;
/** The build keeps at most ten fiscal years of history (engine/glint/metrics/history.py). */
export const MAX_YEARS = 10;
/** Two year ends further apart than this are not one fiscal year after the other (a 53-week year is 371 days). */
export const YEAR_GAP_DAYS = 430;
/** A date label is about this wide in the drawing's units (ten characters at 11 units). */
const LABEL_WIDTH = 62;

const finite = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);
export const isDrawn = (s: Star): s is DrawnStar => s.revenue !== null && s.y !== null;
const daysBetween = (a: string, b: string) => (Date.parse(b) - Date.parse(a)) / 86_400_000;

/**
 * Join the API's revenue and growth histories into fiscal years, oldest first. Only fiscal-year
 * points are used. A year the build lists without a revenue figure is kept, with null: it shows
 * as a dash in the table and a gap in the drawing, never a fill. Growth is matched by the same
 * period end and is null where the build has none.
 */
export function fiscalYears(revenue: readonly HistoryPoint[], growth: readonly HistoryPoint[]): FiscalYear[] {
  const growthAt = new Map(growth.filter((p) => p.basis === "fy" && finite(p.value)).map((p) => [p.period_end, p.value as number]));
  const byEnd = new Map<string, FiscalYear>();
  for (const p of revenue) {
    if (p.basis !== "fy") continue;
    byEnd.set(p.period_end, { periodEnd: p.period_end, revenue: finite(p.value) ? p.value : null, growth: growthAt.get(p.period_end) ?? null });
  }
  return [...byEnd.values()].sort((a, b) => a.periodEnd.localeCompare(b.periodEnd)).slice(-MAX_YEARS);
}

/**
 * Place the years. x: evenly spaced, oldest at the left, one place per year the build lists.
 * y: revenue on a scale that starts at zero, so a star twice as high is twice the revenue (a
 * negative year stretches the scale below zero; `zeroLine` says where zero then is). arm: growth
 * from zero to the fastest year drawn; a year that shrank, stood still or has no growth figure
 * gets the smallest star.
 */
export function constellation(years: readonly FiscalYear[], box: typeof BOX = BOX): Star[] {
  if (years.length === 0) return [];
  const revenues = years.map((y) => y.revenue).filter(finite);
  const top = Math.max(0, ...revenues);
  const fastest = Math.max(0, ...years.map((y) => y.growth ?? 0));
  const x = scalePoint<string>({ domain: years.map((y) => y.periodEnd), range: [box.left, box.width - box.right] });
  const y = scaleLinear<number>({ domain: [Math.min(0, ...revenues), top > 0 ? top : 1], range: [box.height - box.bottom, box.top] });
  const arm = scaleLinear<number>({ domain: [0, fastest > 0 ? fastest : 1], range: [ARM.min, ARM.max], clamp: true });
  const lastDrawn = years.findLastIndex((year) => year.revenue !== null);
  return years.map((year, i) => ({
    ...year,
    x: x(year.periodEnd) ?? box.width / 2,
    y: year.revenue === null ? null : y(year.revenue),
    arm: fastest > 0 && year.growth !== null ? arm(year.growth) : ARM.min,
    latest: i === lastDrawn,
  }));
}

/** Where zero sits when a year's revenue is negative (the scale then runs below zero); null otherwise. */
export function zeroLine(stars: readonly Star[], box: typeof BOX = BOX): number | null {
  const revenues = stars.map((s) => s.revenue).filter(finite);
  const low = Math.min(0, ...revenues);
  if (low >= 0) return null;
  const top = Math.max(0, ...revenues);
  return scaleLinear<number>({ domain: [low, top > 0 ? top : 1], range: [box.height - box.bottom, box.top] })(0);
}

/**
 * The stretches the line joins: stars one fiscal year after the other. The line stops where a year
 * has no revenue figure or where the build skips a year (two ends more than YEAR_GAP_DAYS apart),
 * so it never draws a slope across a year it knows nothing about.
 */
export function runs(stars: readonly Star[]): DrawnStar[][] {
  const out: DrawnStar[][] = [];
  let run: DrawnStar[] = [];
  let previous: Star | null = null;
  for (const star of stars) {
    const follows = previous !== null && isDrawn(previous) && daysBetween(previous.periodEnd, star.periodEnd) <= YEAR_GAP_DAYS;
    if (!isDrawn(star) || !follows) {
      if (run.length > 0) out.push(run);
      run = [];
    }
    if (isDrawn(star)) run.push(star);
    previous = star;
  }
  if (run.length > 0) out.push(run);
  return out;
}

/** True where the line breaks: a year without revenue, or a year the build skips. */
export const hasGap = (stars: readonly Star[]): boolean => stars.some((s) => !isDrawn(s)) || runs(stars).length > 1;

/** Where a date label goes, in the drawing's units. */
export interface LabelSpot {
  x: number;
  y: number;
  anchor: "start" | "end";
}

/**
 * Where the oldest and the latest year's dates go: the oldest under its star and the latest above
 * its star, each clear of every star its text would run across (the next years' stars sit under
 * the latest label when revenue falls, and over the oldest when it starts by falling).
 */
export function labelSpots(stars: readonly Star[], box: typeof BOX = BOX): { first: LabelSpot; last: LabelSpot } | null {
  const drawn = stars.filter(isDrawn);
  const first = drawn[0];
  const last = drawn.at(-1);
  if (!first || !last) return null;
  const firstX = Math.max(4, first.x - first.arm);
  const lastX = Math.min(box.width - 4, last.x + last.arm);
  const under = drawn.filter((s) => s.x >= firstX - s.arm && s.x <= firstX + LABEL_WIDTH + s.arm);
  const over = drawn.filter((s) => s.x <= lastX + s.arm && s.x >= lastX - LABEL_WIDTH - s.arm);
  return {
    first: { x: firstX, y: Math.min(box.height - 6, Math.max(...under.map((s) => s.y + s.arm)) + 15), anchor: "start" },
    last: { x: lastX, y: Math.max(12, Math.min(...over.map((s) => s.y - s.arm)) - 7), anchor: "end" },
  };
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
