"use client";

import { Button, IconButton } from "@/components/ui/Button";
import { formatValue } from "@/lib/format";
import { describeNode } from "@/lib/screen/describe";
import { isGroup, type Condition, type Group, type MetricDefinition, type Screen } from "@/lib/screen/types";

/**
 * Left panel: the screen's top-level filters (one card per sieve step) and its ranking.
 * Step 5 turns each card into the full builder; this is the layout and read view.
 */
export function FilterPanel({
  screen,
  metrics,
  onRemove,
  highlight,
}: {
  screen: Screen;
  metrics: Map<string, MetricDefinition>;
  onRemove: (index: number) => void;
  highlight: number | null;
}) {
  const top = screen.filters?.children ?? [];
  return (
    <div className="space-y-4">
      <section aria-labelledby="filters-h" className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 id="filters-h" className="text-xs font-semibold tracking-widest text-muted uppercase">
            Filters
          </h2>
          <Button aria-label="Add filter" disabled title="The filter builder arrives in step 5">
            + Add
          </Button>
        </div>
        {top.length === 0 ? (
          <p className="rounded border border-dashed border-line-strong p-panel text-sm text-muted">
            No filters yet. Every company in the universe is listed. Pick a preset or add a filter.
          </p>
        ) : (
          <ol className="space-y-2">
            {top.map((node, i) => (
              <li key={i} id={`filter-${i}`} className="scroll-mt-32">
                <FilterCard node={node} metrics={metrics} onRemove={() => onRemove(i)} highlighted={highlight === i} />
              </li>
            ))}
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

function FilterCard({
  node,
  metrics,
  onRemove,
  highlighted,
}: {
  node: Condition | Group;
  metrics: Map<string, MetricDefinition>;
  onRemove: () => void;
  highlighted: boolean;
}) {
  const label = describeNode(node, metrics);
  const group = isGroup(node);
  return (
    <div
      className={`rounded border p-panel text-sm transition-colors duration-200 ease-out ${
        highlighted ? "border-accent bg-accent/10" : group ? "border-dashed border-accent-2/70 bg-surface" : "border-line bg-surface"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          {group && (
            <span className="rounded-sm bg-accent-2/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-widest text-accent-2 uppercase">
              {node.op === "or" ? "Any of (OR)" : "All of (AND)"}
            </span>
          )}
          {group ? (
            <ul className="space-y-1">
              {(node.children ?? []).map((ch, j) => (
                <li key={j} className="rounded bg-surface-2 px-2 py-1">
                  {describeNode(ch, metrics)}
                </li>
              ))}
            </ul>
          ) : (
            <p>{label}</p>
          )}
          {!group && node.missing === "pass" && <p className="text-xs text-muted">Missing values pass</p>}
        </div>
        <IconButton label={`Remove filter: ${label}`} onClick={onRemove}>
          <span aria-hidden>✕</span>
        </IconButton>
      </div>
    </div>
  );
}
