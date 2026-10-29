import type { ReactNode } from "react";
import type { components } from "@/lib/api/types";
import { formatValue, type Unit } from "@/lib/format";

export type HistogramBin = components["schemas"]["HistogramBin"];

/**
 * Distribution under a threshold input. Bins wholly inside the passing range are teal, the rest
 * grey, with a gold marker per threshold. The caption is the caller's: the browser never counts
 * companies itself (the API has no pass count yet; see decisions, contract gap 1).
 */
export function Histogram({
  bins,
  markers,
  pass,
  caption,
  label,
  unit,
}: {
  bins: HistogramBin[];
  markers: number[];
  pass: { min?: number; max?: number } | null;
  caption: ReactNode;
  label: string;
  unit?: Unit;
}) {
  const W = 200;
  const H = 36;
  const lo = bins[0]?.lo ?? 0;
  const hi = bins.at(-1)?.hi ?? 1;
  const span = hi - lo || 1;
  const peak = Math.max(1, ...bins.map((b) => b.count));
  const x = (v: number) => ((Math.min(Math.max(v, lo), hi) - lo) / span) * W;
  const passes = (b: HistogramBin) =>
    pass !== null && (pass.min === undefined || b.lo >= pass.min) && (pass.max === undefined || b.hi <= pass.max);

  return (
    <figure className="space-y-0.5">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block h-9 w-full" role="img" aria-label={label}>
        {bins.map((b) => {
          const h = Math.max((b.count / peak) * (H - 2), b.count > 0 ? 1 : 0);
          return (
            <rect
              key={b.lo}
              x={x(b.lo) + 0.5}
              width={Math.max(x(b.hi) - x(b.lo) - 1, 0.5)}
              y={H - h}
              height={h}
              className={passes(b) ? "fill-accent-2" : "fill-line-strong"}
            />
          );
        })}
        {markers.map((m, i) => (
          <line key={i} x1={x(m)} x2={x(m)} y1={0} y2={H} vectorEffect="non-scaling-stroke" strokeWidth={2} className="stroke-accent" />
        ))}
      </svg>
      {unit && bins.length > 0 && (
        <div aria-hidden className="num flex justify-between text-[10px] text-muted">
          <span>{formatValue(unit, lo)}</span>
          <span>{formatValue(unit, hi)}</span>
        </div>
      )}
      <figcaption className="num text-[11px] text-muted">{caption}</figcaption>
    </figure>
  );
}
