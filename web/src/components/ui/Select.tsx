"use client";

import * as RadixSelect from "@radix-ui/react-select";
import { Icon } from "@/components/ui/Icon";

/**
 * Pick one of a short list (a chart's comparison, a period). Radix behaviour: typeahead, arrow
 * keys, and the list stays on screen. `label` names the control for screen readers.
 */
export function Select<T extends string>({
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
    <RadixSelect.Root value={value} onValueChange={(v) => onChange(v as T)}>
      <RadixSelect.Trigger aria-label={label} className={`inline-flex h-ctl items-center gap-1.5 rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft ${className}`}>
        <RadixSelect.Value />
        <RadixSelect.Icon className="text-muted">
          <Icon name="chevron-down" />
        </RadixSelect.Icon>
      </RadixSelect.Trigger>
      <RadixSelect.Portal>
        <RadixSelect.Content position="popper" sideOffset={6} className="z-50 min-w-(--radix-select-trigger-width) rounded-panel bg-raised p-1 shadow-lift">
          <RadixSelect.Viewport>
            {options.map((o) => (
              <RadixSelect.Item key={o.value} value={o.value} className="flex h-ctl cursor-default items-center rounded-control px-2.5 text-label text-ink-soft outline-none select-none data-highlighted:bg-dune data-highlighted:text-ink data-[state=checked]:text-ink">
                <RadixSelect.ItemText>{o.label}</RadixSelect.ItemText>
              </RadixSelect.Item>
            ))}
          </RadixSelect.Viewport>
        </RadixSelect.Content>
      </RadixSelect.Portal>
    </RadixSelect.Root>
  );
}
