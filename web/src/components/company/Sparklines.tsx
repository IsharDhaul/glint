"use client";

import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import type { components } from "@/lib/api/types";
import { NullValue } from "@/components/ui/NullValue";
import { series } from "@/lib/company";
import { formatCount, formatDate, formatMetric } from "@/lib/format";
import type { MetricDefinition } from "@/lib/screen/types";

type HistoryPoint = components["schemas"]["HistoryPoint"];

// Recharts lives here only: the drawer and company page load this lazily, and table rows never
// render charts (WT-05 gotcha). Animation is off, so reduced motion needs nothing extra.

/** SPEC §2.9 sparklines: per metric, the last 10 FYs and the last 12 TTM points. */
export default function Sparklines({
  history,
  metrics,
}: {
  history: Record<string, HistoryPoint[]>;
  metrics: Map<string, MetricDefinition>;
}) {
  const ids = Object.keys(history).filter((id) => (history[id]?.length ?? 0) > 0);
  if (ids.length === 0) return <p className="text-sm text-muted">This build keeps no history for this company.</p>;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {ids.map((id) => {
        const def = metrics.get(id) ?? { id, name: id, unit: "score" as const };
        return (
          <figure key={id} className="space-y-1 rounded border border-line bg-surface-2/50 p-2">
            <figcaption className="text-xs font-medium">{def.name}</figcaption>
            <div className="grid grid-cols-2 gap-2">
              <Spark label="FY" points={series(history[id], "fy")} def={def} />
              <Spark label="TTM" points={series(history[id], "ttm")} def={def} />
            </div>
          </figure>
        );
      })}
    </div>
  );
}

function Spark({ label, points, def }: { label: string; points: HistoryPoint[]; def: { id: string; name: string; unit: MetricDefinition["unit"] } }) {
  const shown = points.filter((p) => p.value !== null);
  const first = shown[0];
  const last = shown.at(-1);
  // "Latest" is the newest period, even when it is missing (review fix: never an older year's value).
  const newest = points.at(-1);
  const summary =
    first && last
      ? `${def.name}, ${label}: ${formatMetric(def, first.value as number)} (${formatDate(first.period_end)}) to ${formatMetric(def, last.value as number)} (${formatDate(last.period_end)}), ${points.length} points${
          points.length > shown.length ? `, ${points.length - shown.length} missing` : ""
        }`
      : `${def.name}, ${label}: no values`;
  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between text-[10px] text-muted">
        <span>
          {label} · {formatCount(points.length)}
        </span>
        <span className="num text-text">
          {newest && newest.value !== null ? (
            formatMetric(def, newest.value)
          ) : (
            <NullValue note={null} fallbackReason={newest ? `No value for the latest period (${formatDate(newest.period_end)}) in this build.` : "No points in this build."} />
          )}
        </span>
      </div>
      {shown.length > 1 ? (
        <div role="img" aria-label={summary} className="h-10">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 2, right: 2, bottom: 2, left: 2 }} accessibilityLayer={false}>
              <YAxis hide domain={["dataMin", "dataMax"]} />
              <Line type="monotone" dataKey="value" stroke="var(--accent-2)" strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
              <Tooltip
                cursor={{ stroke: "var(--line-strong)" }}
                content={({ active, payload }) => {
                  const p = active ? (payload?.[0]?.payload as HistoryPoint | undefined) : undefined;
                  if (!p) return null;
                  return (
                    <div className="num rounded border border-line-strong bg-surface px-2 py-1 text-[11px] shadow">
                      {formatDate(p.period_end)}: {p.value === null ? "—" : formatMetric(def, p.value)}
                    </div>
                  );
                }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <div role="img" aria-label={summary} className="flex h-10 items-center text-[10px] text-muted">
          Not enough points
        </div>
      )}
    </div>
  );
}
