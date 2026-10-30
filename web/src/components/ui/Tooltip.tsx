import { useId, type ReactNode } from "react";

/**
 * Hover- and keyboard-reachable tooltip (SPEC §3.5). The trigger is focusable and points at the
 * tip with aria-describedby, so screen readers announce it on focus.
 */
export function Tooltip({
  tip,
  children,
  side = "top",
}: {
  tip: ReactNode;
  children: ReactNode;
  side?: "top" | "bottom";
}) {
  const id = useId();
  return (
    <span className="group relative inline-flex">
      <span tabIndex={0} aria-describedby={id} className="cursor-help rounded-sm">
        {children}
      </span>
      <span
        role="tooltip"
        id={id}
        className={`pointer-events-none absolute left-1/2 z-40 hidden w-max max-w-[min(18rem,80vw)] -translate-x-1/2 rounded border border-line-strong bg-surface-2 px-2.5 py-1.5 text-left text-xs font-normal whitespace-normal text-text shadow-lg group-focus-within:block group-hover:block ${
          side === "top" ? "bottom-full mb-1.5" : "top-full mt-1.5"
        }`}
      >
        {tip}
      </span>
    </span>
  );
}
