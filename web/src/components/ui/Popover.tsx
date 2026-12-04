"use client";

import {
  autoUpdate,
  flip,
  FloatingFocusManager,
  FloatingPortal,
  offset,
  safePolygon,
  shift,
  useClick,
  useDismiss,
  useFloating,
  useFocus,
  useHover,
  useInteractions,
  useRole,
  type Placement,
} from "@floating-ui/react";
import { useId, useState, useSyncExternalStore, type HTMLProps, type ReactNode } from "react";

// One popover at a time (PLAN.md §4.9; the v0.1 audit found stacked tooltips). Every Popover
// registers in one store: opening one closes whichever was open. Floating UI keeps it on screen
// (flip and shift at the viewport edge) and handles hover intent, focus and Esc.

let openId: string | null = null;
const listeners = new Set<() => void>();
const setOpenId = (id: string | null) => {
  openId = id;
  listeners.forEach((l) => l());
};
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

/** Close whichever popover is open (DragGrid calls it when a drag starts). */
export function closePopovers(): void {
  setOpenId(null);
}

export type PopoverTriggerProps = HTMLProps<Element> & { ref: (el: Element | null) => void };

/**
 * `trigger` gets the props to spread on the element that opens it (keep that element focusable:
 * a link, a button, or a span with tabIndex 0). `mode`:
 * - "hover": opens on hover (after a short delay) and on focus; read-only content (role tooltip).
 * - "click": opens on click; may hold controls (role dialog).
 */
export function Popover({
  trigger,
  children,
  mode = "hover",
  placement = "bottom-start",
  label,
  className = "",
}: {
  trigger: (props: PopoverTriggerProps) => ReactNode;
  children: ReactNode | (() => ReactNode);
  mode?: "hover" | "click";
  placement?: Placement;
  /** The dialog's accessible name; required in click mode, where the content is a dialog. */
  label?: string;
  className?: string;
}) {
  const id = useId();
  const current = useSyncExternalStore(subscribe, () => openId, () => null);
  const open = current === id;
  // The theme in force at the trigger, so a portalled popover inside a [data-theme] region (the
  // kitchen sink) matches its trigger, not <html>.
  const [theme, setTheme] = useState<string | undefined>(undefined);

  const { refs, floatingStyles, context } = useFloating({
    open,
    onOpenChange: (next, _event, reason) => {
      if (next) {
        setTheme(refs.domReference.current?.closest("[data-theme]")?.getAttribute("data-theme") ?? undefined);
        setOpenId(id);
      } else if (openId === id || reason === "escape-key") setOpenId(null);
    },
    placement,
    middleware: [offset(6), flip({ padding: 8 }), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate,
  });
  // Floating UI's ref setters are stable callbacks, not ref values (react-hooks/refs can't tell).
  const { setReference, setFloating } = refs;

  const hover = useHover(context, { enabled: mode === "hover", delay: { open: 300, close: 80 }, handleClose: safePolygon() });
  const focus = useFocus(context, { enabled: mode === "hover" });
  const click = useClick(context, { enabled: mode === "click" });
  const dismiss = useDismiss(context);
  const role = useRole(context, { role: mode === "hover" ? "tooltip" : "dialog" });
  const { getReferenceProps, getFloatingProps } = useInteractions([hover, focus, click, dismiss, role]);

  return (
    <>
      {trigger({ ...getReferenceProps(), ref: setReference } as PopoverTriggerProps)}
      {open && (
        <FloatingPortal>
          {/* Click popovers may hold controls: focus moves in, Tab stays near the trigger, and Esc
              or closing returns focus to it. Hover popovers are read-only and never take focus. */}
          <FloatingFocusManager context={context} disabled={mode === "hover"} modal={false} returnFocus>
            <div
              aria-label={mode === "click" ? label : undefined}
              ref={setFloating}
              style={floatingStyles}
              data-theme={theme}
              data-popover=""
              {...getFloatingProps()}
              className={`z-50 w-max max-w-[min(20rem,calc(100vw-1rem))] rounded-panel border border-line-strong bg-paper p-3 text-meta text-ink-soft shadow-overlay motion-safe:animate-[panel-in_var(--dur-quick)_var(--ease-out)] ${className}`}
            >
              {typeof children === "function" ? children() : children}
            </div>
          </FloatingFocusManager>
        </FloatingPortal>
      )}
    </>
  );
}
