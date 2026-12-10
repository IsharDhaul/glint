"use client";

import { LinePath } from "@visx/shape";
import Link from "next/link";
import { useId, useMemo, useRef } from "react";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { NullValue } from "@/components/ui/NullValue";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id } from "@/components/ui/Type";
import { useHistory } from "@/lib/api/hooks";
import { formatDate, formatFrac, formatUsd } from "@/lib/format";
import { metricHref } from "@/lib/metricText";
import { BOX, constellation, fieldDots, fiscalYears, hasGap, isDrawn, labelSpots, runs, starPath, zeroLine } from "./constellation";

// The two series the drawing reads, by the metric ids the build keeps history for.
const REVENUE = "revenue_ttm";
const GROWTH = "revenue_growth_yoy";
// The faint field behind the stars: the same 46 dots on every render (decoration, not data).
const FIELD = fieldDots(46, 62);
// A card with a tooltip inside rises above the cards after it while the pointer or focus is in it:
// a reveal is its own stacking layer, and the tooltip would otherwise be drawn under the next card.
// One step is enough, and it keeps the card under the page's sticky bars (z-10 and up).
const RAISE = "relative hover:z-1 focus-within:z-1";

/** +10.5% / −3.2%: growth always carries its sign, so the colour is never the only cue. */
const growthText = (g: number) => `${g > 0 ? "+" : ""}${formatFrac(g)}`;

/**
 * Revenue by fiscal year as a constellation (WT-62 step 2): one star per fiscal year, left to
 * right; height is revenue, on a scale from zero; a bigger star is a faster year; the latest year
 * is in the accent with its date. Revenue and growth are the API's fiscal-year history for the
 * company (up to ten years); nothing is computed here. The table beside the drawing lists every
 * year with the same two figures, so the drawing never says anything the table does not. A year
 * is named by the day it ended. `reportBuild` is the build the report around it was written from:
 * the history is the current build's, and when the two differ the card says so.
 */
export function RevenueConstellation({ ticker, reportBuild }: { ticker: string; reportBuild?: string | null }) {
  const revenue = useHistory(ticker, REVENUE);
  const growth = useHistory(ticker, GROWTH);
  const stars = useMemo(() => constellation(fiscalYears(revenue.data?.points ?? [], growth.data?.points ?? [])), [revenue.data, growth.data]);
  const caption = useId();
  const box = useRef<HTMLElement>(null);
  const drawnStars = stars.filter(isDrawn);
  // Registered once the figure is drawn (the hook reads the ref when `disabled` turns false). No rail outside Home.
  const drawn = Boolean(revenue.data && growth.data) && !revenue.error && !growth.error && drawnStars.length >= 2;
  useSkyFocus(box, { rail: false, disabled: !drawn });

  if (revenue.error || growth.error) {
    return <ErrorState source="Revenue by fiscal year" onRetry={() => void Promise.all([revenue.refetch(), growth.refetch()])} />;
  }
  if (!revenue.data || !growth.data) {
    return (
      <div role="status" aria-label="Loading revenue by fiscal year">
        <Skeleton shape="block" className="h-64" />
      </div>
    );
  }
  const first = drawnStars[0];
  const last = drawnStars.at(-1);
  const spots = labelSpots(stars);
  // One year is a point, not a trend, and none is nothing: say so instead of leaving a hole.
  if (!first || !last || !spots || drawnStars.length < 2) {
    return (
      <p data-constellation="none" className="text-label text-muted">
        This build keeps {drawnStars.length === 1 ? "one fiscal year" : "no fiscal years"} of revenue history for {ticker}, so there is no chart of revenue by year to draw. The figures below are the report&apos;s own.
      </p>
    );
  }
  const faint = drawnStars.some((s) => s.growth === null);
  const broken = hasGap(stars);
  const zero = zeroLine(stars);
  const build = revenue.data.build_id;
  const year = (iso: string) => formatDate(iso);

  return (
    // The card rises as it enters (MOTION.md §5) and is the report's primary card: the one box the
    // sky points at. The figure holds still inside it, so its box is measured where it belongs.
    <Reveal className={RAISE}>
      <figure ref={box} aria-labelledby={caption} data-constellation="drawn" className="flex flex-wrap items-center gap-6 rounded-panel bg-paper-sky p-5 shadow-card ring-1 ring-line">
        <svg
          viewBox={`0 0 ${BOX.width} ${BOX.height}`}
          role="img"
          aria-label={`Revenue drawn as a constellation of ${drawnStars.length} stars, one per fiscal year, from the year ended ${year(first.periodEnd)} to the year ended ${year(last.periodEnd)}, with bigger stars in the years of fastest growth. The table beside it has every figure.`}
          className="w-62 max-w-full flex-none rounded-control bg-well"
        >
          <g aria-hidden>
            {FIELD.map((d, i) => (
              <circle key={i} cx={d.x} cy={d.y} r={d.r} fillOpacity={d.opacity} className="fill-ink" />
            ))}
          </g>
          {zero !== null && <line x1={BOX.left - 10} x2={BOX.width - BOX.right + 10} y1={zero} y2={zero} strokeWidth={1} strokeDasharray="2 3" className="stroke-muted" />}
          {/* The line joins one fiscal year to the next and stops at a year the build has no revenue for. */}
          {runs(stars).map((run) => (
            <LinePath key={run[0]!.periodEnd} data={run} x={(s) => s.x} y={(s) => s.y} strokeWidth={1} strokeOpacity={0.55} className="fill-none stroke-brand-soft" />
          ))}
          <circle cx={last.x} cy={last.y} r={15} fillOpacity={0.16} className="fill-brand" />
          {drawnStars.map((s) => (
            <path key={s.periodEnd} data-star={s.periodEnd} d={starPath(s.x, s.y, s.arm)} fillOpacity={s.latest ? 1 : s.growth === null ? 0.5 : 0.92} className={s.latest ? "fill-brand" : "fill-ink"}>
              <title>{`Year to ${year(s.periodEnd)}: ${formatUsd(s.revenue)}, ${s.growth === null ? "no growth figure" : growthText(s.growth)}`}</title>
            </path>
          ))}
          <text x={spots.first.x} y={spots.first.y} textAnchor={spots.first.anchor} className="num fill-muted text-meta">
            {year(first.periodEnd)}
          </text>
          <text x={spots.last.x} y={spots.last.y} textAnchor={spots.last.anchor} className="num fill-ink text-meta">
            {year(last.periodEnd)}
          </text>
        </svg>
        <div className="min-w-48 flex-1">
          <table className="num w-full text-label">
            <caption className="sr-only">Revenue by fiscal year, newest first, with its growth on the fiscal year before</caption>
            <thead className="sr-only">
              <tr>
                <th scope="col">Fiscal year ended</th>
                <th scope="col">Revenue</th>
                <th scope="col">Growth on the year before</th>
              </tr>
            </thead>
            <tbody>
              {[...stars].reverse().map((s) => (
                <tr key={s.periodEnd} data-year={s.periodEnd} className="border-t border-line">
                  <th scope="row" className="w-24 py-1 text-left font-normal text-ink-soft">
                    <span className="sr-only">Year to </span>
                    <DateText iso={s.periodEnd}>{year(s.periodEnd)}</DateText>
                  </th>
                  <td className="py-1 text-ink">{s.revenue === null ? <NullValue note={null} fallbackReason="The build has no revenue figure for this fiscal year." /> : formatUsd(s.revenue)}</td>
                  <td className={`py-1 text-right ${s.growth === null ? "" : s.growth < 0 ? "text-neg" : "text-pos"}`}>
                    {s.growth === null ? <NullValue note={null} fallbackReason="The build has no growth figure for this year: there is no year before it to compare with, or a figure it needs is missing." /> : growthText(s.growth)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <figcaption id={caption} className="basis-full text-meta text-muted">
          One star per fiscal year, named by the day it ended: <DateText iso={first.periodEnd}>{year(first.periodEnd)}</DateText> to <DateText iso={last.periodEnd}>{year(last.periodEnd)}</DateText>. Higher is more revenue. A bigger star is a faster
          year.
          {faint && " A year with no growth figure is drawn small and faint."}
          {broken && " The line breaks at a year the build has no revenue for."}
          {zero !== null && " The dashed line is zero."}{" "}
          <Link href={metricHref(REVENUE)} className="underline underline-offset-2">
            Revenue
          </Link>{" "}
          and{" "}
          <Link href={metricHref(GROWTH)} className="underline underline-offset-2">
            growth on the fiscal year before
          </Link>{" "}
          are Glint metrics on a fiscal-year basis
          {build && (
            <>
              , from build <Id>{build}</Id>
            </>
          )}
          .
          {build && reportBuild && build !== reportBuild && (
            <span data-build-differs className="mt-1 block text-ink-soft">
              That is the current build. The report on this page was written from build <Id>{reportBuild}</Id>, so its own figures can differ from these.
            </span>
          )}
        </figcaption>
      </figure>
    </Reveal>
  );
}
