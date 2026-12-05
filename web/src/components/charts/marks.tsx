"use client";

// Custom marks on visx (PLAN.md D12): the sieve, a histogram, the percentile tick, the conviction
// meter and the sparkline. Each draws only the numbers it's given, in theme tokens (SVG
// attributes take var()), and carries a text alternative computed from the same numbers.

import { Group } from "@visx/group";
import { PatternLines } from "@visx/pattern";
import { useParentSize } from "@visx/responsive";
import { scaleLinear } from "@visx/scale";
import { Bar, Line, LinePath } from "@visx/shape";
import { useId } from "react";
import { formatCount, formatPercentile, formatValue } from "@/lib/format";
import { NullValue } from "@/components/ui/NullValue";
import { cssVar } from "@/lib/tokens";

/** The no-data hatch: nodata at 45°, never colour alone. */
function Hatch({ id }: { id: string }) {
  return <PatternLines id={id} height={5} width={5} stroke={cssVar("nodata")} strokeWidth={1.5} orientation={["diagonal"]} />;
}

// ---------------------------------------------------------------- sieve

export type SieveStage = { label: string; kept: number; failed: number; noData: number };

/**
 * The sieve: one tray per stage, every tray against the same frame (the universe), so a stage
 * reads as how much of everything is still in. Kept is brand, failed is dune, no data is hatched.
 */
export function Sieve({ universe, stages, label }: { universe: number; stages: SieveStage[]; label: string }) {
  const { parentRef, width } = useParentSize({ debounceTime: 50 });
  const hatch = useId();
  const x = scaleLinear({ domain: [0, Math.max(universe, 1)], range: [0, Math.max(width, 1)] });
  return (
    <ol ref={parentRef as never} aria-label={label} className="space-y-2">
      {stages.map((s, i) => (
        <li key={i} aria-label={`${s.label}: ${formatCount(s.kept)} kept, ${formatCount(s.failed)} failed, ${formatCount(s.noData)} had no data.`}>
          <div aria-hidden className="flex items-baseline justify-between gap-2 text-meta">
            <span className="truncate text-ink-soft">{s.label}</span>
            <span className="num font-semibold text-ink">{formatCount(s.kept)}</span>
          </div>
          <svg aria-hidden width={width} height={10} className="block overflow-visible">
            <defs>
              <Hatch id={`${hatch}-${i}`} />
            </defs>
            <rect width={width} height={10} rx={2} fill={cssVar("dune")} />
            <Bar x={0} width={x(s.kept)} height={10} rx={2} fill={cssVar("brand")} />
            <Bar x={x(s.kept + s.failed)} width={x(s.noData)} height={10} fill={`url(#${hatch}-${i})`} />
          </svg>
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------- histogram

export type Bin = { x0: number; x1: number; count: number };

/**
 * A distribution: bins kept by the threshold in brand, the rest in line-strong; the threshold is
 * the user's hand (purple). A bin the threshold splits is drawn in two.
 */
export function Histogram({
  bins,
  threshold,
  keep = "above",
  label,
  unit = "frac",
  height = 96,
}: {
  bins: Bin[];
  threshold?: number;
  keep?: "above" | "below";
  label: string;
  unit?: Parameters<typeof formatValue>[0];
  height?: number;
}) {
  const { parentRef, width } = useParentSize({ debounceTime: 50 });
  const lo = bins[0]?.x0 ?? 0;
  const hi = bins.at(-1)?.x1 ?? 1;
  const max = Math.max(1, ...bins.map((b) => b.count));
  const x = scaleLinear({ domain: [lo, hi], range: [0, Math.max(width, 1)] });
  const y = scaleLinear({ domain: [0, max], range: [height, 0] });
  // Bins wholly on the kept side are counted. A bin the threshold splits could go either way, so
  // the caption gives a range instead of guessing how its companies divide.
  const kept = threshold === undefined ? null : bins.reduce((n, b) => n + ((keep === "above" ? b.x0 >= threshold : b.x1 <= threshold) ? b.count : 0), 0);
  const straddling = threshold === undefined ? 0 : bins.reduce((n, b) => n + (b.x0 < threshold && b.x1 > threshold ? b.count : 0), 0);
  return (
    <figure ref={parentRef as never} className="m-0">
      <svg role="img" aria-label={label} width={width} height={height + 2} className="block overflow-visible">
        {bins.map((b, i) => {
          const bx = x(b.x0);
          const bw = Math.max(0, x(b.x1) - bx - 1);
          const by = y(b.count);
          const split = threshold !== undefined && b.x0 < threshold && b.x1 > threshold ? x(threshold) - bx : null;
          const isKept = threshold === undefined || (keep === "above" ? b.x0 >= threshold : b.x1 <= threshold);
          if (split === null) return <Bar key={i} x={bx} y={by} width={bw} height={height - by} fill={cssVar(isKept ? "brand" : "line-strong")} />;
          const [left, right] = keep === "above" ? (["line-strong", "brand"] as const) : (["brand", "line-strong"] as const);
          return (
            <Group key={i}>
              <Bar x={bx} y={by} width={split} height={height - by} fill={cssVar(left)} />
              <Bar x={bx + split} y={by} width={Math.max(0, bw - split)} height={height - by} fill={cssVar(right)} />
            </Group>
          );
        })}
        {threshold !== undefined && <Line from={{ x: x(threshold), y: 0 }} to={{ x: x(threshold), y: height }} stroke={cssVar("hand")} strokeWidth={2} />}
        <Line from={{ x: 0, y: height + 1 }} to={{ x: width, y: height + 1 }} stroke={cssVar("line-strong")} />
      </svg>
      <figcaption className="mt-1 flex justify-between text-meta text-muted">
        <span className="num">{formatValue(unit, lo)}</span>
        {kept !== null && threshold !== undefined && (
          <span>
            <span className="num">{straddling > 0 ? `${formatCount(kept)}–${formatCount(kept + straddling)}` : formatCount(kept)}</span> {keep === "above" ? "at or above" : "at or below"} <span className="num">{formatValue(unit, threshold)}</span>
          </span>
        )}
        <span className="num">{formatValue(unit, hi)}</span>
      </figcaption>
    </figure>
  );
}

// ---------------------------------------------------------------- percentile tick

/** A sector percentile: a track, a tick at the median (p50), the company's dot, and "p87". */
export function PercentileTick({ p, label, width = 120 }: { p: number; label: string; width?: number }) {
  const x = scaleLinear({ domain: [0, 1], range: [5, width - 5], clamp: true });
  return (
    <span className="inline-flex items-center gap-2">
      <svg role="img" aria-label={`${label}: ${formatPercentile(p)} in its sector`} width={width} height={12} className="block">
        <Line from={{ x: 0, y: 6 }} to={{ x: width, y: 6 }} stroke={cssVar("line-strong")} strokeWidth={2} />
        <Line from={{ x: x(0.5), y: 1 }} to={{ x: x(0.5), y: 11 }} stroke={cssVar("muted")} strokeWidth={2} />
        <circle cx={x(p)} cy={6} r={5} fill={cssVar("brand")} stroke={cssVar("paper")} strokeWidth={2} />
      </svg>
      <span aria-hidden className="num w-9 text-right text-meta text-muted">
        {formatPercentile(p)}
      </span>
    </span>
  );
}

// ---------------------------------------------------------------- meter

/**
 * The conviction meter (WT-34's agent room): −1 (reject) to +1 (approve), labelled as the agents'
 * opinion, never a fact (principle 10). The needle moves only when a new turn lands.
 */
export function Meter({ value, label = "Conviction", note = "The agents' opinion, not a forecast." }: { value: number; label?: string; note?: string }) {
  const grad = useId();
  const v = Math.max(-1, Math.min(1, value));
  const pct = ((v + 1) / 2) * 100;
  const word = v <= -1 / 3 ? "leaning reject" : v >= 1 / 3 ? "leaning approve" : "near hold";
  return (
    <figure className="m-0">
      <div role="meter" aria-label={label} aria-valuemin={-1} aria-valuemax={1} aria-valuenow={v} aria-valuetext={`${word}, on a scale from reject to approve`} className="relative h-4.5">
        <svg aria-hidden width="100%" height={10} className="absolute top-1 block">
          <defs>
            <linearGradient id={grad}>
              <stop offset="0%" stopColor={cssVar("neg")} />
              <stop offset="50%" stopColor={cssVar("line-strong")} />
              <stop offset="100%" stopColor={cssVar("pos")} />
            </linearGradient>
          </defs>
          <rect width="100%" height={10} rx={5} fill={`url(#${grad})`} />
        </svg>
        {/* The needle rides a track the meter's width, moved by transform (Hallmark 10a: never
            animate left); the clip bleeds 2px each side so the needle shows whole at either end. */}
        <span aria-hidden className="absolute inset-y-0 -inset-x-0.5 overflow-hidden">
          <span className="absolute inset-y-0 inset-x-0.5 transition-transform duration-500 ease-out" style={{ transform: `translateX(${pct}%)` }}>
            <span className="absolute inset-y-0 left-0 w-1 -translate-x-1/2 rounded-control bg-ink" />
          </span>
        </span>
      </div>
      <div aria-hidden className="mt-1 flex justify-between text-meta text-muted">
        <span>Reject</span>
        <span>Hold</span>
        <span>Approve</span>
      </div>
      <figcaption className="mt-1 text-meta text-muted">{note}</figcaption>
    </figure>
  );
}

// ---------------------------------------------------------------- sparkline

/** A small line: blue when the last value is at or above the first, vermilion when below. */
export function Sparkline({ values, label, width = 90, height = 24 }: { values: number[]; label: string; width?: number; height?: number }) {
  if (values.length < 2) return <NullValue note={null} fallbackReason="Fewer than two values, so there is no line to draw." />;
  const first = values[0] as number;
  const last = values.at(-1) as number;
  const up = last >= first;
  const x = scaleLinear({ domain: [0, values.length - 1], range: [1, width - 1] });
  const y = scaleLinear({ domain: [Math.min(...values), Math.max(...values)], range: [height - 2, 2] });
  const change = first !== 0 ? last / first - 1 : null;
  const text = change === null ? `${label}: ${values.length} points.` : `${label}: ${up ? "up" : "down"} ${formatValue("frac", Math.abs(change))} over ${values.length} points.`;
  return (
    <svg role="img" aria-label={text} width={width} height={height} className="inline-block align-middle">
      <LinePath data={values} x={(_, i) => x(i)} y={(d) => y(d)} stroke={cssVar(up ? "pos" : "neg")} strokeWidth={1.5} strokeLinejoin="round" fill="none" />
    </svg>
  );
}
