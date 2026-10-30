"use client";

import { MetricValue } from "@/components/ui/MetricValue";
import { formatCount } from "@/lib/format";
import type { MetricDefinition, NearMiss } from "@/lib/screen/types";

/** Companies that failed exactly one top-level filter (SPEC §2.7). Step 8 adds the full panel. */
export function NearMisses({
  items,
  metrics,
  onOpen,
  labelFor,
}: {
  items: NearMiss[];
  metrics: Map<string, MetricDefinition>;
  onOpen: (ticker: string) => void;
  /** Label for the failed filter, built from the screen (format.ts), not the API string. */
  labelFor: (m: NearMiss) => string;
}) {
  if (items.length === 0) return null;
  return (
    <details className="rounded border border-line bg-surface" open>
      <summary className="cursor-pointer px-panel py-2 text-xs font-semibold tracking-widest text-muted uppercase">
        Near misses <span className="font-normal normal-case">(failed exactly one filter) · {formatCount(items.length)}</span>
      </summary>
      <ul className="divide-y divide-line border-t border-line text-sm">
        {items.map((m) => {
          const def = metrics.get(m.metric) ?? { id: m.metric, unit: "text" as const };
          return (
            <li key={`${m.cik}-${m.failed_label}`}>
              <button
                type="button"
                onClick={() => onOpen(m.ticker)}
                className="flex h-row w-full items-center gap-3 px-cell text-left hover:bg-surface-2"
              >
                <span className="w-20 shrink-0 font-mono text-accent">{m.ticker}</span>
                <span className="min-w-0 truncate text-muted">failed <span className="text-text">{labelFor(m)}</span> with</span>
                <span className="num shrink-0">
                  <MetricValue def={def} value={m.value} note={null} />
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}
