"use client";

import { LinePath } from "@visx/shape";
import Link from "next/link";
import { useId, useMemo, useRef } from "react";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { Id } from "@/components/ui/Type";
import { useHistory } from "@/lib/api/hooks";
import { formatFrac, formatUsd } from "@/lib/format";
import { metricHref } from "@/lib/metricText";
import { MISSING_GLYPH } from "@/lib/notes";
import { BOX, constellation, fieldDots, fiscalYears, starPath } from "./constellation";

// The two series the drawing reads, by the metric ids the build keeps history for.
const REVENUE = "revenue_ttm";
const GROWTH = "revenue_growth_yoy";
// The faint field behind the stars: the same 46 dots on every render (decoration, not data).
const FIELD = fieldDots(46, 62);

/** +10.5% / −3.2%: growth always carries its sign, so the colour is never the only cue. */
const growthText = (g: number) => `${g > 0 ? "+" : ""}${formatFrac(g)}`;

/**
 * Revenue by fiscal year as a constellation (WT-62 step 2): one star per fiscal year, left to
 * right; height is revenue, on a scale from zero; a bigger star is a faster year; the latest year
 * is in the accent with its label. Revenue and growth are the API's fiscal-year history for the
 * company (up to ten years); nothing is computed here. The table beside the drawing lists every
 * star's year with the same two figures, so the drawing never says anything the table does not.
 */
export function RevenueConstellation({ ticker }: { ticker: string }) {
  const revenue = useHistory(ticker, REVENUE);
  const growth = useHistory(ticker, GROWTH);
  const stars = useMemo(() => constellation(fiscalYears(revenue.data?.points ?? [], growth.data?.points ?? [])), [revenue.data, growth.data]);
  const caption = useId();
  const box = useRef<HTMLElement>(null);
  // Registered once the figure is drawn (the hook reads the ref when `disabled` turns false). No rail outside Home.
  const drawn = Boolean(revenue.data && growth.data) && !revenue.error && !growth.error && stars.length >= 2;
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
  // One year is a point, not a trend: the report's own figures carry it.
  const first = stars[0];
  const last = stars.at(-1);
  if (!first || !last || stars.length < 2) return null;
  const faint = stars.some((s) => s.growth === null);
  const build = revenue.data.build_id;

  return (
    // The card rises as it enters (MOTION.md §5) and is the report's primary card: the one box the
    // sky points at. The figure holds still inside it, so its box is measured where it belongs.
    <Reveal>
    <figure ref={box} aria-labelledby={caption} data-constellation className="flex flex-wrap items-center gap-6 rounded-panel bg-paper-sky p-5 shadow-card ring-1 ring-line">
      <svg
        viewBox={`0 0 ${BOX.width} ${BOX.height}`}
        role="img"
        aria-label={`Revenue drawn as a constellation of ${stars.length} stars, one per fiscal year from ${first.label} to ${last.label}, with bigger stars in the years of fastest growth. The table beside it has every figure.`}
        className="w-62 max-w-full flex-none rounded-control bg-well"
      >
        <g aria-hidden>
          {FIELD.map((d, i) => (
            <circle key={i} cx={d.x} cy={d.y} r={d.r} fillOpacity={d.opacity} className="fill-ink" />
          ))}
        </g>
        <LinePath data={stars} x={(s) => s.x} y={(s) => s.y} strokeWidth={1} strokeOpacity={0.55} className="fill-none stroke-brand-soft" />
        <circle cx={last.x} cy={last.y} r={15} fillOpacity={0.16} className="fill-brand" />
        {stars.map((s) => (
          <path key={s.periodEnd} data-star={s.label} d={starPath(s.x, s.y, s.arm)} fillOpacity={s.latest ? 1 : s.growth === null ? 0.5 : 0.92} className={s.latest ? "fill-brand" : "fill-ink"}>
            <title>{`${s.label}: ${formatUsd(s.revenue)}, ${s.growth === null ? "no growth figure" : growthText(s.growth)}`}</title>
          </path>
        ))}
        <text x={Math.max(4, first.x - 10)} y={Math.min(BOX.height - 8, first.y + first.arm + 18)} className="num fill-muted text-meta">
          {first.label}
        </text>
        <text x={last.x - 5} y={Math.max(12, last.y - last.arm - 8)} textAnchor="end" className="num fill-ink text-meta">
          {last.label}
        </text>
      </svg>
      <div className="min-w-48 flex-1">
        <table className="num w-full text-label">
          <caption className="sr-only">Revenue by fiscal year, newest first, with its growth on the fiscal year before</caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">Fiscal year</th>
              <th scope="col">Revenue</th>
              <th scope="col">Growth on the year before</th>
            </tr>
          </thead>
          <tbody>
            {[...stars].reverse().map((s) => (
              <tr key={s.periodEnd} data-year={s.label} className="border-t border-line">
                <th scope="row" className="w-16 py-1 text-left font-normal text-ink-soft">
                  {s.label}
                </th>
                <td className="py-1 text-ink">{formatUsd(s.revenue)}</td>
                <td className={`py-1 text-right ${s.growth === null ? "text-muted" : s.growth < 0 ? "text-neg" : "text-pos"}`}>
                  {s.growth === null ? <span title="The build has no growth figure for this year">{MISSING_GLYPH}</span> : growthText(s.growth)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <figcaption id={caption} className="basis-full text-meta text-muted">
        One star per fiscal year, {first.label} to {last.label}. Higher is more revenue. A bigger star is a faster year.
        {faint && " A year with no growth figure is drawn small and faint."}{" "}
        <Link href={metricHref(REVENUE)} className="underline underline-offset-2">
          Revenue
        </Link>{" "}
        and{" "}
        <Link href={metricHref(GROWTH)} className="underline underline-offset-2">
          growth on the fiscal year before
        </Link>{" "}
        are Glint metrics on a fiscal-year basis{build && (
          <>
            , from build <Id>{build}</Id>
          </>
        )}
        .
      </figcaption>
    </figure>
    </Reveal>
  );
}
