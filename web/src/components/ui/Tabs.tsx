"use client";

import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

export type Tab = { id: string; label: ReactNode; disabled?: boolean };

/**
 * Tabs (WAI-ARIA tabs pattern, automatic activation): ←/→ move and select, Home/End jump; only
 * the selected tab is in the tab order. Controlled, so the selected tab can live in the URL.
 * The underline is the user's hand (purple), as in the mockup.
 */
export function Tabs({
  label,
  tabs,
  selected,
  onSelect,
  children,
}: {
  label: string;
  tabs: Tab[];
  selected: string;
  onSelect: (id: string) => void;
  /** The selected tab's panel. */
  children: ReactNode;
}) {
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const enabled = tabs.filter((t) => !t.disabled);

  const onKey = (e: KeyboardEvent) => {
    const i = enabled.findIndex((t) => t.id === selected);
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: enabled.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const next = enabled[(to + enabled.length) % enabled.length];
    if (!next) return;
    onSelect(next.id);
    refs.current[next.id]?.focus();
  };

  return (
    <div>
      <div role="tablist" aria-label={label} onKeyDown={onKey} className="flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t) => {
          const on = t.id === selected;
          return (
            <button
              key={t.id}
              ref={(el) => {
                refs.current[t.id] = el;
              }}
              type="button"
              role="tab"
              id={`${base}-tab-${t.id}`}
              aria-selected={on}
              aria-controls={`${base}-panel`}
              tabIndex={on ? 0 : -1}
              disabled={t.disabled}
              onClick={() => onSelect(t.id)}
              className={`-mb-px border-b-2 px-2.5 py-2 text-label whitespace-nowrap transition-colors duration-150 ease-out disabled:cursor-not-allowed disabled:opacity-50 ${
                on ? "border-hand font-semibold text-ink" : "border-transparent text-muted hover:text-ink-soft"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${selected}`} tabIndex={0} className="pt-4">
        {children}
      </div>
    </div>
  );
}
