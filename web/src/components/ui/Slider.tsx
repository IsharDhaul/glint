"use client";

import * as RadixSlider from "@radix-ui/react-slider";

/**
 * A single-value slider (the valuation assumptions, the approval size). Radix behaviour: arrow
 * keys, Home and End, a 44px touch target. The filled track and the thumb are the hand, because
 * the value is the user's choice. The current value is shown by the caller, formatted by
 * lib/format.ts, and announced through `valueText`.
 */
export function Slider({
  label,
  value,
  min,
  max,
  step,
  onChange,
  onCommit,
  valueText,
  disabled,
  className = "",
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  /** Fires when the user lets go: the moment to ask the server (the browser computes no DCF). */
  onCommit?: (v: number) => void;
  valueText: string;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <RadixSlider.Root
      className={`relative flex h-touch w-full touch-none items-center select-none data-disabled:opacity-50 md:h-6 ${className}`}
      value={[value]}
      min={min}
      max={max}
      step={step}
      disabled={disabled}
      onValueChange={([v]) => v !== undefined && onChange(v)}
      onValueCommit={([v]) => v !== undefined && onCommit?.(v)}
    >
      <RadixSlider.Track className="relative h-1 grow rounded-full bg-line-strong">
        <RadixSlider.Range className="absolute h-full rounded-full bg-hand" />
      </RadixSlider.Track>
      <RadixSlider.Thumb aria-label={label} aria-valuetext={valueText} className="block size-4 rounded-full bg-hand ring-3 ring-paper" />
    </RadixSlider.Root>
  );
}
