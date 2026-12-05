import { Icon } from "@/components/ui/Icon";
import type { ReactNode } from "react";
import { Popover, type PopoverTriggerProps } from "./Popover";

/**
 * Hover- and keyboard-reachable tooltip (SPEC §3.5), on the kit's single Popover (WT-27: the v0.1
 * audit found CSS tooltips stacking and clipped under the sticky header). One opens at a time,
 * portalled above everything, flipped and shifted to stay on screen; Esc closes it. When the
 * trigger is itself a link or button, pass children as a function: it gets the props to spread on
 * that control (ref, focus and hover handlers, aria-describedby while open), and no extra tab stop
 * is added.
 */
export function Tooltip({
  tip,
  children,
  side = "top",
  className = "",
}: {
  tip: ReactNode;
  children: ReactNode | ((trigger: PopoverTriggerProps) => ReactNode);
  side?: "top" | "bottom";
  /** On the wrapper, e.g. `min-w-0` so a truncating trigger can shrink inside a grid cell. */
  className?: string;
}) {
  return (
    <Popover
      mode="hover"
      placement={side}
      className="px-3 py-2 text-left font-normal whitespace-normal"
      trigger={(p) =>
        typeof children === "function" ? (
          <span className={`inline-flex ${className}`}>{children(p)}</span>
        ) : (
          <span {...p} tabIndex={0} className={`inline-flex cursor-help rounded-control ${className}`}>
            {children}
          </span>
        )
      }
    >
      {tip}
    </Popover>
  );
}

/**
 * An info button beside a heading: the explanation lives here, not in a subtitle under every
 * section (Visual standard). `label` names it for screen readers ("About the sieve").
 */
export function InfoTip({ label, children, side = "bottom" }: { label: string; children: ReactNode; side?: "top" | "bottom" }) {
  return (
    <Tooltip tip={children} side={side}>
      <span role="img" aria-label={label} className="inline-flex size-5 items-center justify-center text-meta text-muted hover:text-ink-soft">
        <Icon name="info" />
      </span>
    </Tooltip>
  );
}
