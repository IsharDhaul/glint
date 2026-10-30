"use client";

import { useEffect, useId, useRef, useState } from "react";

// SPEC §3.3 keyboard table, plus the extras the UI added. Shown with "?" or the header button.
const SHORTCUTS: [string[], string][] = [
  [["/"], "Search metrics (open the metric picker)"],
  [["f"], "Add a filter"],
  [["j", "k"], "Move between result rows"],
  [["↑", "↓"], "Move between result rows (when a row has focus)"],
  [["Home", "End"], "First / last result row"],
  [["Enter"], "Open the company drawer for the focused row"],
  [["Esc"], "Close the drawer, picker or menu"],
  [["?"], "Show this list"],
];

function typingIn(el: EventTarget | null): boolean {
  return el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName));
}

/** Keyboard shortcuts dialog: "?" anywhere (not while typing), or the header button. */
export function ShortcutsHelp() {
  const [open, setOpen] = useState(false);
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "?" && !typingIn(e.target) && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        opener.current = document.activeElement as HTMLElement | null;
        setOpen(true);
      } else if (e.key === "Escape" && open) {
        e.preventDefault();
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (open) closeRef.current?.focus();
    else opener.current?.focus();
  }, [open]);

  return (
    <>
      <button
        type="button"
        aria-keyshortcuts="?"
        onClick={(e) => {
          opener.current = e.currentTarget;
          setOpen(true);
        }}
        className="inline-flex h-7 items-center rounded border border-line-strong px-2 text-xs text-muted hover:text-text"
      >
        <span aria-hidden>⌨ </span>Shortcuts
      </button>
      {open && (
        <div className="fixed inset-x-0 top-banner bottom-0 z-50 flex items-start justify-center bg-bg/60 p-4 pt-[15vh]" onMouseDown={() => setOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            onMouseDown={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              // One focusable element: keep Tab inside the dialog.
              if (e.key === "Tab") {
                e.preventDefault();
                closeRef.current?.focus();
              }
            }}
            className="w-full max-w-md rounded-lg border border-line-strong bg-surface p-panel shadow-2xl"
          >
            <div className="mb-3 flex items-center justify-between">
              <h2 id={titleId} className="text-sm font-semibold">
                Keyboard shortcuts
              </h2>
              <button ref={closeRef} type="button" onClick={() => setOpen(false)} className="rounded px-2 py-0.5 text-sm text-muted hover:text-text">
                Close <span className="text-xs">(Esc)</span>
              </button>
            </div>
            <dl className="space-y-1.5 text-sm">
              {SHORTCUTS.map(([keys, what]) => (
                <div key={what} className="flex items-center justify-between gap-4">
                  <dt className="flex gap-1">
                    {keys.map((k) => (
                      <kbd key={k} className="min-w-6 rounded border border-line-strong bg-surface-2 px-1.5 text-center font-mono text-xs">
                        {k}
                      </kbd>
                    ))}
                  </dt>
                  <dd className="text-right text-muted">{what}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 text-xs text-muted">Shortcuts are off while you type in a field.</p>
          </div>
        </div>
      )}
    </>
  );
}
