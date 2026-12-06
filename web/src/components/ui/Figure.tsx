"use client";

import type { ReactNode } from "react";
import { useTickedNumber } from "@/lib/useTickedNumber";

/**
 * A headline figure: a value over its label. The number moves only when its value changes
 * (motion rule 2, HANDOFF.md §2): it counts to the new value and shows the hand's underline
 * briefly; reduced motion shows the new value at once. `format` comes from lib/format.ts, the
 * one place numbers are formatted. Screen readers get the final value.
 */
export function Figure({
  value,
  format,
  label,
  note,
  size = "lg",
  tone = "ink",
  className = "",
}: {
  value: number;
  format: (n: number) => string;
  label?: ReactNode;
  note?: ReactNode;
  size?: "md" | "lg";
  tone?: "ink" | "brand";
  className?: string;
}) {
  const { shown, changed } = useTickedNumber(value, 400, false);
  return (
    <div className={className}>
      <span className={`num relative inline-block font-semibold ${size === "lg" ? "text-figure-xl" : "text-figure"} ${tone === "brand" ? "text-brand" : "text-ink"}`}>
        <span aria-hidden>{format(shown)}</span>
        <span className="sr-only">{format(value)}</span>
        <span aria-hidden data-changed={changed || undefined} className="absolute inset-x-0 -bottom-0.5 h-0.5 rounded-full bg-hand opacity-0 transition-opacity duration-200 data-changed:opacity-100" />
      </span>
      {label && <div className="text-prose text-ink-soft">{label}</div>}
      {note && <div className="text-meta text-muted">{note}</div>}
    </div>
  );
}
