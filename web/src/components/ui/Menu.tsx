"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export type MenuItem = { id: string; label: ReactNode; hint?: ReactNode; onSelect: () => void };

/**
 * Menu button (WAI-ARIA menu pattern): Enter/Space/↓ opens and focuses the first item,
 * ↑/↓/Home/End move, Esc closes and returns focus, clicking outside closes.
 */
export function Menu({ label, items, align = "end" }: { label: ReactNode; items: MenuItem[]; align?: "start" | "end" }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    itemRefs.current[0]?.focus();
    const onDown = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  const onMenuKey = (e: React.KeyboardEvent) => {
    const els = itemRefs.current.filter((x): x is HTMLButtonElement => x !== null);
    const i = els.indexOf(document.activeElement as HTMLButtonElement);
    const go = (j: number) => els[(j + els.length) % els.length]?.focus();
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(els.length - 1);
    else if (e.key === "Escape") close();
    else if (e.key === "Tab") setOpen(false);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className="inline-flex h-ctl items-center gap-1.5 rounded border border-line-strong bg-surface-2 px-3 text-sm transition-colors duration-150 ease-out hover:border-accent"
      >
        {label} <span aria-hidden>▾</span>
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          onKeyDown={onMenuKey}
          className={`absolute top-full z-40 mt-1 w-72 rounded border border-line-strong bg-surface-2 p-1 shadow-xl ${align === "end" ? "right-0" : "left-0"}`}
        >
          {items.map((item, i) => (
            <button
              key={item.id}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              onClick={() => {
                item.onSelect();
                close();
              }}
              className="block w-full rounded-sm px-2.5 py-1.5 text-left text-sm hover:bg-surface focus:bg-surface focus:outline-none"
            >
              <span className="block">{item.label}</span>
              {item.hint && <span className="block text-xs text-muted">{item.hint}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
