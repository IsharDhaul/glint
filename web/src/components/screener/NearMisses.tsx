"use client";

import { useId, useState } from "react";
import { MetricValue } from "@/components/ui/MetricValue";
import { NullValue } from "@/components/ui/NullValue";
import { formatCount } from "@/lib/format";
import { countByFilter, describeDistance, describeThreshold, nearMissNote, nearMissUnit } from "@/lib/screen/nearMiss";
import type { MetricDefinition, NearMiss } from "@/lib/screen/types";

// The contract has NearMiss.note now; this only shows if the API sends a null value without one.
const NO_NOTE = "Missing value; no reason given.";

/**
 * Near misses (SPEC §2.7): companies that pass the universe and fail exactly one top-level
 * filter, closest first (the API's order). Each row: the failed filter, the company's value,
 * the threshold it missed, and how far off it was. Rows open the drawer.
 */
export function NearMisses({
  items,
  enabled,
  onToggle,
  metrics,
  onOpen,
  labelFor,
}: {
  items: NearMiss[];
  /** screen.near_misses */
  enabled: boolean;
  onToggle: (on: boolean) => void;
  metrics: Map<string, MetricDefinition>;
  onOpen: (ticker: string) => void;
  /** Label for the failed filter, built from the screen (format.ts), not the API string. */
  labelFor: (m: NearMiss) => string;
}) {
  const [only, setOnly] = useState<string | null>(null);
  const [open, setOpen] = useState(true);
  const bodyId = useId();
  const groups = countByFilter(items);
  const activeOnly = only && groups.some((g) => g.key === only) ? only : null;
  const shown = activeOnly ? items.filter((m) => m.failed_filter_path.join(".") === activeOnly) : items;

  return (
    <section aria-labelledby="nm-h" className="rounded border border-line bg-surface">
      <div className="flex flex-wrap items-center gap-2 px-panel py-2">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((o) => !o)}
          className="flex items-center gap-1.5 text-left"
        >
          <span aria-hidden className={`text-xs text-muted transition-transform duration-150 ${open ? "rotate-90" : ""}`}>
            ▸
          </span>
          <h2 id="nm-h" className="text-xs font-semibold tracking-widest text-muted uppercase">
            Near misses
          </h2>
          <span className="text-xs text-muted">
            (failed exactly one filter){enabled ? ` · ${formatCount(items.length)}` : ""}
          </span>
        </button>
        <label className="ml-auto flex items-center gap-1.5 text-xs text-muted">
          <input type="checkbox" checked={enabled} onChange={(e) => onToggle(e.target.checked)} className="accent-accent" />
          Compute near misses
        </label>
      </div>

      {open && (
        <div id={bodyId} className="border-t border-line">
          {!enabled ? (
            <p className="px-panel py-3 text-sm text-muted">Near misses are off for this screen.</p>
          ) : items.length === 0 ? (
            <p className="px-panel py-3 text-sm text-muted">No company in the universe failed exactly one filter.</p>
          ) : (
            <>
              {groups.length > 1 && (
                <div role="group" aria-label="Show near misses for" className="flex flex-wrap gap-1 px-panel pt-2">
                  <FilterChip active={activeOnly === null} onClick={() => setOnly(null)}>
                    All · {formatCount(items.length)}
                  </FilterChip>
                  {groups.map((g) => {
                    const first = items.find((m) => m.failed_filter_path.join(".") === g.key);
                    return (
                      <FilterChip key={g.key} active={activeOnly === g.key} onClick={() => setOnly(g.key)}>
                        {first ? labelFor(first) : g.key} · {formatCount(g.count)}
                      </FilterChip>
                    );
                  })}
                </div>
              )}
              <ul className="divide-y divide-line text-sm">
                {shown.map((m) => {
                  const unit = nearMissUnit(m, metrics);
                  const distance = describeDistance(m, metrics);
                  return (
                    <li key={`${m.cik}-${m.failed_filter_path.join(".")}`}>
                      <div
                        onClick={() => onOpen(m.ticker)}
                        className="grid w-full cursor-pointer grid-cols-[5.5rem_minmax(0,1fr)] items-baseline gap-x-3 gap-y-0.5 px-cell py-1.5 text-left hover:bg-surface-2 md:grid-cols-[5.5rem_minmax(0,14rem)_minmax(0,1fr)_auto]"
                      >
                        <button type="button" onClick={(e) => { e.stopPropagation(); onOpen(m.ticker); }} className="justify-self-start rounded-sm font-mono text-accent underline-offset-2 hover:underline" aria-label={`Open ${m.ticker}, ${m.name}`}>
                          {m.ticker}
                        </button>
                        <span className="truncate text-muted">
                          {m.name} · {m.sector}
                        </span>
                        <span className="col-start-2 min-w-0 md:col-start-auto">
                          <span className="text-muted">failed </span>
                          <span className="break-words">{labelFor(m)}</span>
                        </span>
                        <span className="num col-start-2 flex flex-wrap items-baseline gap-x-2 md:col-start-auto md:justify-end">
                          <span>
                            <span className="sr-only">value </span>
                            {m.value === null ? (
                              <NullValue note={nearMissNote(m)} fallbackReason={NO_NOTE} />
                            ) : (
                              <MetricValue def={{ id: m.cmp.startsWith("pct_rank") ? "" : m.metric, unit }} value={m.value} note={null} />
                            )}
                          </span>
                          {(m.value !== null && m.note) || (m.threshold === null && m.cmp !== "is_null" && m.cmp !== "not_null") ? (
                            // What the value was compared with is missing (small sector, median ≤ 0, or no threshold sent).
                            <span className="text-muted">
                              vs <NullValue note={m.note} fallbackReason="No threshold to compare with, and no reason given." />
                            </span>
                          ) : (
                            <span className="text-muted">vs {describeThreshold(m, metrics)}</span>
                          )}
                          {distance && <span className="text-xs text-warn">{distance}</span>}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function FilterChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`h-6 max-w-72 truncate rounded-full border px-2.5 text-xs ${active ? "border-accent bg-accent/10 text-accent" : "border-line-strong text-muted hover:text-text"}`}
    >
      {children}
    </button>
  );
}
