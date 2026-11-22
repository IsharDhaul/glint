"use client";

import { Icon } from "@/components/ui/Icon";
import { memo, useRef } from "react";
import { useScrollEdges } from "@/lib/useScrollEdges";
import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";

export type FunnelStep = components["schemas"]["FunnelStep"];

/**
 * "The sluice" (DESIGN.md): one tray per step, each narrower than the last. The tray's inner bar
 * is scaled by √(remaining / universe) so late steps stay visible next to a 6,000-company start.
 * The universe tray counts what the universe excludes; filter trays count what they remove, and
 * how much of that was for missing data rather than a failed test.
 */
export const SieveBar = memo(function SieveBar({
  steps,
  onSelect,
  dimmed = false,
  labelFor = (s) => s.label,
}: {
  steps: FunnelStep[];
  onSelect?: (step: FunnelStep) => void;
  dimmed?: boolean;
  /** Display label per step; defaults to the API's. */
  labelFor?: (step: FunnelStep) => string;
}) {
  const scroller = useRef<HTMLOListElement>(null);
  useScrollEdges(scroller);
  const start = steps[0]?.remaining ?? 0;
  return (
    <ol
      ref={scroller}
      aria-label="Sieve: companies remaining after each filter"
      className={`fade-x flex items-stretch gap-1 overflow-x-auto pb-1 transition-opacity duration-200 ease-out ${dimmed ? "opacity-50" : ""}`}
    >
      {steps.map((step, i) => {
        const last = i === steps.length - 1;
        const universe = step.index === 0;
        const share = start > 0 ? Math.sqrt(step.remaining / start) : 0;
        const label = labelFor(step);
        const removedText = universe ? `${formatCount(step.removed)} outside the universe` : `${formatCount(step.removed)} removed`;
        return (
          <li key={step.index} className="flex min-w-28 shrink-0 items-stretch gap-1">
            <button
              type="button"
              onClick={() => onSelect?.(step)}
              disabled={!onSelect}
              title={label}
              aria-label={`${label}: ${formatCount(step.remaining)} remain, ${removedText}${
                step.removed_missing > 0 ? `, ${formatCount(step.removed_missing)} of them for missing data` : ""
              }${step.binding ? ", binding filter" : ""}${last && !universe ? ", final result" : ""}`}
              className={`group flex w-full max-w-64 flex-col gap-1 rounded-panel border px-2.5 py-1.5 text-left transition-colors duration-150 ease-out enabled:hover:bg-dune ${
                step.binding ? "border-forest bg-forest/10" : last ? "border-line-strong bg-dune" : "border-line bg-paper"
              }`}
            >
              <span className="flex items-center gap-1.5 text-meta text-muted">
                <span className="truncate">{label}</span>
                {step.binding && (
                  <span className="shrink-0 text-meta text-ink">removes the most</span>
                )}
              </span>
              <span className={`num text-prose leading-none font-semibold ${last ? "text-forest" : "text-ink-soft"}`}>
                {formatCount(step.remaining)}
              </span>
              <span aria-hidden className="flex h-1.5 justify-center rounded-full bg-line">
                <span
                  className={`h-full rounded-full transition-[width] duration-200 ease-out ${step.binding || last ? "bg-forest" : "bg-forest"}`}
                  style={{ width: `${Math.max(share * 100, 2)}%` }}
                />
              </span>
              {(step.removed > 0 || !universe) && (
                <span className="num text-meta text-muted">
                  −{formatCount(step.removed)}
                  {universe && " excluded"}
                  {step.removed_missing > 0 && <span className="text-caution"> · −{formatCount(step.removed_missing)} missing</span>}
                </span>
              )}
            </button>
            {!last && (
              <span aria-hidden className="self-center text-meta text-muted">
                <Icon name="chevron-right" />
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
});
