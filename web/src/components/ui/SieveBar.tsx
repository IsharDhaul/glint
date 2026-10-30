import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";

export type FunnelStep = components["schemas"]["FunnelStep"];

/**
 * "The sluice" (DESIGN.md): one tray per step, each narrower than the last. The tray's inner bar
 * is scaled by √(remaining / universe) so late steps stay visible next to a 6,000-company start.
 * The universe tray counts what the universe excludes; filter trays count what they remove, and
 * how much of that was for missing data rather than a failed test.
 */
export function SieveBar({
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
  const start = steps[0]?.remaining ?? 0;
  return (
    <ol
      aria-label="Sieve: companies remaining after each filter"
      className={`flex items-stretch gap-1 overflow-x-auto pb-1 transition-opacity duration-200 ease-out ${dimmed ? "opacity-50" : ""}`}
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
              className={`group flex w-full max-w-64 flex-col gap-1 rounded border px-2.5 py-1.5 text-left transition-colors duration-150 ease-out enabled:hover:bg-surface-2 ${
                step.binding ? "border-accent bg-accent/10" : last ? "border-line-strong bg-surface-2" : "border-line bg-surface"
              }`}
            >
              <span className="flex items-center gap-1.5 text-[11px] text-muted">
                <span className="truncate">{label}</span>
                {step.binding && (
                  <span className="shrink-0 rounded-sm bg-accent px-1 text-[10px] font-semibold tracking-wide text-on-accent uppercase">binding</span>
                )}
              </span>
              <span className={`num text-base leading-none font-semibold ${last ? "text-accent" : "text-text"}`}>
                {last && <span aria-hidden>◆ </span>}
                {formatCount(step.remaining)}
              </span>
              <span aria-hidden className="flex h-1.5 justify-center rounded-full bg-line">
                <span
                  className={`h-full rounded-full transition-[width] duration-200 ease-out ${step.binding || last ? "bg-accent" : "bg-accent-2"}`}
                  style={{ width: `${Math.max(share * 100, 2)}%` }}
                />
              </span>
              {(step.removed > 0 || !universe) && (
                <span className="num text-[11px] text-muted">
                  −{formatCount(step.removed)}
                  {universe && " excluded"}
                  {step.removed_missing > 0 && <span className="text-warn"> · −{formatCount(step.removed_missing)} missing</span>}
                </span>
              )}
            </button>
            {!last && (
              <span aria-hidden className="self-center text-xs text-muted">
                ▸
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
