"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { IconButton } from "@/components/ui/Button";
import { BADGE_COLUMNS } from "@/lib/screen/columns";
import type { MetricDefinition } from "@/lib/screen/types";
import { columnDef } from "./columns";
import { CATEGORY_LABEL } from "./MetricPicker";

const FIELDS = ["name", "sector", "exchange"];

/**
 * Column picker: the chosen columns in order (move up/down, remove), then every other metric by
 * category with a search. Ticker is always first and the badge columns are always on.
 */
export function ColumnPicker({
  columns,
  metrics,
  ranked,
  onChange,
}: {
  /** Chosen columns without ticker. */
  columns: string[];
  metrics: Map<string, MetricDefinition>;
  ranked: boolean;
  onChange: (columns: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    search.current?.focus();
    const onDown = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const available = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const ids = [...FIELDS, ...(ranked ? ["rank_score"] : []), ...[...metrics.keys()].filter((id) => !(BADGE_COLUMNS as readonly string[]).includes(id))];
    return ids
      .filter((id) => !columns.includes(id))
      .filter((id) => !needle || columnDef(id, metrics).label.toLowerCase().includes(needle) || id.includes(needle));
  }, [q, columns, metrics, ranked]);

  const move = (i: number, d: -1 | 1) => {
    const next = columns.slice();
    const j = i + d;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j] as string, next[i] as string];
    onChange(next);
  };

  const groupOf = (id: string) => metrics.get(id)?.category ?? "classification";

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex h-ctl items-center gap-1.5 rounded border border-line-strong bg-surface-2 px-3 text-sm hover:border-accent"
      >
        Columns <span aria-hidden>▾</span>
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Choose columns"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              setOpen(false);
              button.current?.focus();
            }
          }}
          className="absolute top-full right-0 z-30 mt-1 flex max-h-[60vh] w-80 flex-col rounded border border-line-strong bg-surface-2 shadow-xl"
        >
          <div className="border-b border-line p-2">
            <p className="mb-1 text-[10px] font-semibold tracking-widest text-muted uppercase">Shown, in order</p>
            <ol className="space-y-0.5">
              <li className="flex h-7 items-center px-1 text-sm text-muted">Ticker (pinned)</li>
              {columns.map((id, i) => (
                <li key={id} className="flex h-7 items-center gap-1 rounded px-1 text-sm hover:bg-surface">
                  <span className="flex-1 truncate">{columnDef(id, metrics).label}</span>
                  <IconButton label={`Move ${columnDef(id, metrics).label} left`} onClick={() => move(i, -1)} disabled={i === 0} className="size-6">
                    <span aria-hidden>↑</span>
                  </IconButton>
                  <IconButton label={`Move ${columnDef(id, metrics).label} right`} onClick={() => move(i, 1)} disabled={i === columns.length - 1} className="size-6">
                    <span aria-hidden>↓</span>
                  </IconButton>
                  <IconButton label={`Hide ${columnDef(id, metrics).label}`} onClick={() => onChange(columns.filter((c) => c !== id))} className="size-6">
                    <span aria-hidden>✕</span>
                  </IconButton>
                </li>
              ))}
            </ol>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            <input
              ref={search}
              aria-label="Search columns"
              placeholder="Add a column…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="mb-1 h-ctl w-full rounded border border-line-strong bg-bg px-2 text-sm outline-none focus:border-accent"
            />
            <ul aria-label="Available columns">
              {available.map((id, i) => {
                const header = i === 0 || groupOf(available[i - 1] as string) !== groupOf(id);
                return (
                  <li key={id}>
                    {header && <p className="px-1 pt-2 text-[10px] font-semibold tracking-widest text-muted uppercase">{CATEGORY_LABEL[groupOf(id)]}</p>}
                    <button
                      type="button"
                      onClick={() => onChange([...columns, id])}
                      className="flex h-7 w-full items-center justify-between rounded px-1 text-left text-sm hover:bg-surface"
                    >
                      <span>{columnDef(id, metrics).label}</span>
                      <span aria-hidden className="text-muted">
                        +
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
