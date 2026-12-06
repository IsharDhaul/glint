"use client";

import * as RadixToggleGroup from "@radix-ui/react-toggle-group";

/**
 * A segmented choice between a few options that are all visible (Long or Short, 1Y / 3Y / 5Y /
 * Max). Radix behaviour: arrow keys move, one option is always selected. The selected segment
 * is a brand fill; the group is named by `label`.
 */
export function ToggleGroup<T extends string>({
  label,
  value,
  onChange,
  options,
  className = "",
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: readonly { value: T; label: string }[];
  className?: string;
}) {
  return (
    <RadixToggleGroup.Root type="single" aria-label={label} value={value} onValueChange={(v) => v && onChange(v as T)} className={`inline-flex overflow-hidden rounded-control border border-line-strong ${className}`}>
      {options.map((o) => (
        <RadixToggleGroup.Item key={o.value} value={o.value} className="h-ctl px-3.5 text-label text-ink-soft transition-colors duration-150 hover:bg-dune data-[state=on]:bg-brand data-[state=on]:font-medium data-[state=on]:text-on-brand">
          {o.label}
        </RadixToggleGroup.Item>
      ))}
    </RadixToggleGroup.Root>
  );
}
