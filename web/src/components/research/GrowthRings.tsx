import { useId } from "react";
import { claimSource, claimValue, type Claim } from "@/lib/research";
import { formatDate } from "@/lib/format";

/**
 * Revenue by fiscal year as tree rings (HANDOFF.md §5): one ring per year, oldest in the middle,
 * each ring's radius in proportion to that year's revenue, so a wide gap between rings is a year
 * of growth and rings that touch are a flat year. The list beside it carries the same figures
 * with their sources; the drawing is decoration for that list.
 */
export function GrowthRings({ years }: { years: readonly Claim[] }) {
  const title = useId();
  if (years.length < 2) return null;
  const max = Math.max(...years.map((y) => y.value));
  if (!(max > 0)) return null;
  return (
    <figure aria-labelledby={title} className="grid items-center gap-6 rounded-panel bg-well p-5 sm:grid-cols-[13rem_minmax(0,1fr)]">
      <svg aria-hidden viewBox="-104 -104 208 208" className="mx-auto size-52 text-brand">
        {years.map((y, i) => (
          <circle key={y.id} r={Math.max(4, (y.value / max) * 100)} fill="none" stroke="currentColor" strokeWidth={i === years.length - 1 ? 2.5 : 1.25} strokeOpacity={0.35 + (0.65 * (i + 1)) / years.length} />
        ))}
      </svg>
      <div className="min-w-0">
        <figcaption id={title} className="text-label font-semibold text-ink">
          Revenue by fiscal year, as rings
        </figcaption>
        <p className="mt-1 text-meta text-muted">Oldest year in the middle. Each ring&apos;s radius is in proportion to that year&apos;s revenue.</p>
        <ol className="mt-3 space-y-1 text-label">
          {years.map((y) => (
            <li key={y.id} className="flex items-baseline gap-3">
              <span className="num w-24 shrink-0 text-muted">to {formatDate(y.period_end)}</span>
              <span className="num font-semibold text-ink">{claimValue(y)}</span>
            </li>
          ))}
        </ol>
        <p className="mt-2 text-meta text-muted">{claimSource(years.at(-1)!)}</p>
      </div>
    </figure>
  );
}
