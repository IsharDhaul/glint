"use client";

import { formatCount } from "@/lib/format";
import { useTickedNumber } from "@/lib/useTickedNumber";

/**
 * A count that ticks to its new value when an edit or a new close changes it, with a short purple
 * underline to show it moved (PLAN.md §4.9: motion only answers a change). The first value shows
 * at once; reduced motion shows every value at once, underline included. Screen readers get the
 * final value only (aria-live on the container is the caller's choice).
 */
export function CountTick({ value, format = formatCount, className = "" }: { value: number; format?: (n: number) => string; className?: string }) {
  const { shown, changed } = useTickedNumber(value);
  return (
    <span className={`num relative ${className}`}>
      <span aria-hidden>{format(shown)}</span>
      <span className="sr-only">{format(value)}</span>
      <span
        aria-hidden
        data-changed={changed || undefined}
        className="absolute inset-x-0 -bottom-0.5 h-0.5 rounded-full bg-hand opacity-0 transition-opacity duration-200 data-changed:opacity-100"
      />
    </span>
  );
}
