"use client";

import { Button, IconButton } from "@/components/ui/Button";
import type { components } from "@/lib/api/types";
import { formatCount, formatValue } from "@/lib/format";
import type { NodePath } from "@/lib/screen/filters";
import { isGroup, type Condition, type MetricDefinition, type Screen, type Sector } from "@/lib/screen/types";
import { ConditionEditor } from "./ConditionEditor";

type FunnelStep = components["schemas"]["FunnelStep"];

/** Where the metric picker's choice goes. */
export type PickTarget = { mode: "add" } | { mode: "new_or" } | { mode: "add_to_group"; top: number } | { mode: "replace"; path: NodePath };

/**
 * Left panel: top-level AND filters (one card per sieve step), each either a condition or one
 * level of OR group, then the ranking. SPEC §3.2 / WT-05 step 5.
 */
export function FilterPanel({
  screen,
  metrics,
  sectors,
  steps,
  highlight,
  onUpdate,
  onRemove,
  onPick,
}: {
  screen: Screen;
  metrics: Map<string, MetricDefinition>;
  sectors: Sector[];
  /** Funnel step per top-level filter (null if the filter is incomplete and didn't run). */
  steps: (FunnelStep | null)[];
  highlight: number | null;
  onUpdate: (path: NodePath, c: Condition) => void;
  onRemove: (path: NodePath) => void;
  onPick: (target: PickTarget) => void;
}) {
  const top = screen.filters?.children ?? [];
  return (
    <div className="space-y-4">
      <section aria-labelledby="filters-h" className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h2 id="filters-h" className="text-xs font-semibold tracking-widest text-muted uppercase">
            Filters <span className="font-normal normal-case">{screen.filters?.op === "or" ? "(any one may pass)" : "(all must pass)"}</span>
          </h2>
          <div className="flex gap-1">
            <Button onClick={() => onPick({ mode: "new_or" })} title="Add a group where any one condition passes">
              + OR
            </Button>
            <Button onClick={() => onPick({ mode: "add" })} aria-keyshortcuts="f" data-add-filter>
              + Filter
            </Button>
          </div>
        </div>
        {top.length === 0 ? (
          <p className="rounded border border-dashed border-line-strong p-panel text-sm text-muted">
            No filters yet: every company in the universe is listed. Pick a preset or add a filter (press <kbd className="font-mono">f</kbd>).
          </p>
        ) : (
          <ol className="space-y-2">
            {top.map((node, i) => {
              const step = steps[i] ?? undefined;
              const lit = highlight === i;
              return (
                <li
                  key={i}
                  id={`filter-${i}`}
                  tabIndex={-1}
                  className={`scroll-mt-32 rounded border p-panel transition-colors duration-200 ease-out ${
                    lit ? "border-accent bg-accent/10" : step?.binding ? "border-accent/60 bg-surface" : isGroup(node) ? "border-dashed border-accent-2/70 bg-surface" : "border-line bg-surface"
                  }`}
                >
                  {step?.binding && (
                    <span className="mb-1 inline-block rounded-sm bg-accent px-1 text-[10px] font-semibold tracking-wide text-on-accent uppercase">binding</span>
                  )}
                  {isGroup(node) ? (
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="rounded-sm bg-accent-2/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-widest text-accent-2 uppercase">Any of (OR)</span>
                        <IconButton label="Remove OR group" onClick={() => onRemove({ top: i })}>
                          <span aria-hidden>✕</span>
                        </IconButton>
                      </div>
                      <ul className="space-y-2">
                        {(node.children ?? []).map((ch, j) =>
                          isGroup(ch) ? (
                            <li key={j} className="text-xs text-muted">
                              Nested group (edit in JSON; the UI supports one level).
                            </li>
                          ) : (
                            <li key={j} className="rounded bg-surface-2 p-2">
                              <ConditionEditor
                                compact
                                cond={ch}
                                metrics={metrics}
                                sectors={sectors}
                                onChange={(c) => onUpdate({ top: i, child: j }, c)}
                                onRemove={() => onRemove({ top: i, child: j })}
                                onChangeMetric={() => onPick({ mode: "replace", path: { top: i, child: j } })}
                              />
                            </li>
                          ),
                        )}
                      </ul>
                      <Button variant="ghost" className="w-full justify-center" onClick={() => onPick({ mode: "add_to_group", top: i })}>
                        + Add to group
                      </Button>
                      {step && <GroupCaption step={step} />}
                    </div>
                  ) : (
                    <ConditionEditor
                      cond={node}
                      metrics={metrics}
                      sectors={sectors}
                      step={step}
                      onChange={(c) => onUpdate({ top: i }, c)}
                      onRemove={() => onRemove({ top: i })}
                      onChangeMetric={() => onPick({ mode: "replace", path: { top: i } })}
                    />
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </section>

      {screen.rank && (
        <section aria-labelledby="rank-h" className="space-y-2">
          <h2 id="rank-h" className="text-xs font-semibold tracking-widest text-muted uppercase">
            Rank by
          </h2>
          <div className="space-y-1 rounded border border-line bg-surface p-panel text-sm">
            {screen.rank.factors.map((f) => (
              <div key={f.metric} className="flex justify-between gap-2">
                <span>{metrics.get(f.metric)?.name ?? f.metric}</span>
                <span className="num text-muted">
                  {formatValue("frac", f.weight / (screen.rank?.factors.reduce((s, x) => s + x.weight, 0) || 1))}
                </span>
              </div>
            ))}
            <p className="pt-1 text-xs text-muted">
              {screen.rank.method === "rank_sum" ? "Sum of ranks" : "Percentile composite"} · within {screen.rank.within}
            </p>
          </div>
        </section>
      )}
    </div>
  );
}

function GroupCaption({ step }: { step: FunnelStep }) {
  return (
    <p className="num text-[11px] text-muted">
      Group: {formatCount(step.remaining)} kept · {formatCount(step.removed)} removed
      {step.removed_missing > 0 && <span className="text-warn"> ({formatCount(step.removed_missing)} for missing data)</span>}
    </p>
  );
}
