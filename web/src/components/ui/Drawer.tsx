"use client";

import { Icon } from "@/components/ui/Icon";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { IconButton } from "./Button";

/**
 * Right-hand drawer (company quick view). Esc and the backdrop close it; focus moves in on open,
 * stays inside while open, and returns to the opener on close.
 */
export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  // onClose is read through a ref so a parent re-render (often a new arrow) never re-runs the
  // effect below, which would bounce focus to the opener and back (review fix).
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onCloseRef.current();
      } else if (e.key === "Tab" && panel.current) {
        const focusables = panel.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])',
        );
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (!first || !last) return;
        if (e.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus();
    };
  }, [open]);

  return (
    <div className={`fixed inset-x-0 top-banner bottom-0 z-30 ${open ? "" : "pointer-events-none"}`} aria-hidden={!open}>
      <div
        onClick={onClose}
        className={`absolute inset-0 bg-ink/20 transition-opacity duration-200 ease-out ${open ? "opacity-100" : "opacity-0"}`}
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        inert={!open}
        className={`absolute top-0 bottom-0 right-0 flex w-full max-w-xl flex-col rounded-l-sheet bg-paper shadow-overlay transition-transform duration-[160ms] ease-out focus:outline-none ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <header className="flex items-start justify-between gap-3 border-b border-line p-panel">
          <div className="min-w-0">
            <h2 id={titleId} className="truncate text-section font-semibold text-ink">
              {title}
            </h2>
            {subtitle && <div className="mt-0.5 text-meta text-muted">{subtitle}</div>}
          </div>
          <IconButton label="Close (Esc)" onClick={onClose}>
            <Icon name="close" />
          </IconButton>
        </header>
        <div className="in-sheet flex-1 overflow-y-auto p-panel">{children}</div>
      </div>
    </div>
  );
}
