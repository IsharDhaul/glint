import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";

export type HistogramBin = components["schemas"]["HistogramBin"];

/**
 * Distribution under a threshold input. Bins on the passing side are teal, the rest grey, and a
 * gold marker sits at the threshold. `passCount` comes from the API: the browser never counts.
 */
export function Histogram({
  bins,
  threshold,
  passSide,
  passCount,
  label,
}: {
  bins: HistogramBin[];
  threshold: number | null;
  passSide: "above" | "below";
  passCount: number | null;
  label: string;
}) {
  const W = 200;
  const H = 36;
  const lo = bins[0]?.lo ?? 0;
  const hi = bins.at(-1)?.hi ?? 1;
  const span = hi - lo || 1;
  const peak = Math.max(1, ...bins.map((b) => b.count));
  const x = (v: number) => ((Math.min(Math.max(v, lo), hi) - lo) / span) * W;
  const passes = (b: HistogramBin) =>
    threshold !== null && (passSide === "above" ? b.lo >= threshold : b.hi <= threshold);

  return (
    <figure className="space-y-1">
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
        {threshold !== null && (
          <line
            x1={x(threshold)}
            x2={x(threshold)}
            y1={0}
            y2={H}
            vectorEffect="non-scaling-stroke"
            strokeWidth={2}
            className="stroke-accent"
          />
        )}
      </svg>
      <figcaption className="num text-[11px] text-muted">
        {passCount === null ? "Pass count unavailable" : `${formatCount(passCount)} companies pass`}
      </figcaption>
    </figure>
  );
}
