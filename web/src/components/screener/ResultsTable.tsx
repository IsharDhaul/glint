"use client";

import { MetricValue } from "@/components/ui/MetricValue";
import { Tooltip } from "@/components/ui/Tooltip";
import { formatCount } from "@/lib/format";
import type { MetricDefinition, ResultRow } from "@/lib/screen/types";
import { columnDef } from "./columns";

/**
 * Results area. Step 4 = layout: a plain table with the pinned ticker, display-only cells and
 * row → drawer. Step 6 swaps in TanStack Table + Virtual with sorting and the column picker.
 */
export function ResultsTable({
  rows,
  total,
  columns,
  metrics,
  selected,
  onOpen,
}: {
  rows: ResultRow[];
  total: number;
  columns: string[];
  metrics: Map<string, MetricDefinition>;
  selected: string | null;
  onOpen: (ticker: string) => void;
}) {
  const cols = columns.filter((c) => c !== "ticker").map((c) => columnDef(c, metrics));
  return (
    <section aria-labelledby="results-h" className="space-y-2">
      <div className="flex items-baseline gap-2">
        <h2 id="results-h" className="text-xs font-semibold tracking-widest text-muted uppercase">
          Results
        </h2>
        <p className="num text-xs text-muted">
          {rows.length < total ? `Showing ${formatCount(rows.length)} of ${formatCount(total)}` : `${formatCount(total)} companies`}
        </p>
      </div>
      <div className="max-h-[70vh] overflow-auto rounded border border-line">
        <table className="w-full border-collapse text-sm">
          <thead className="sticky top-0 z-10 bg-surface-2 text-left text-xs text-muted">
            <tr className="h-row">
              <th scope="col" className="w-10 px-cell text-right font-medium">
                #
              </th>
              <th scope="col" className="sticky left-0 z-10 bg-surface-2 px-cell font-medium">
                Ticker
              </th>
              {cols.map((c) => (
                <th key={c.id} scope="col" className={`px-cell font-medium whitespace-nowrap ${c.numeric ? "text-right" : ""}`}>
                  {c.definition ? (
                    <Tooltip tip={c.definition} side="bottom">
                      {c.label}
                    </Tooltip>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr
                key={r.cik}
                tabIndex={0}
                aria-selected={selected === r.ticker}
                onClick={() => onOpen(r.ticker)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") onOpen(r.ticker);
                }}
                className="group h-row cursor-pointer border-t border-line hover:bg-surface-2 focus-visible:bg-surface-2 aria-selected:bg-accent/10"
              >
                <td className="num px-cell text-right text-muted">{formatCount(r.rank ?? i + 1)}</td>
                <td className="sticky left-0 bg-bg px-cell font-mono font-medium text-accent group-hover:bg-surface-2">{r.ticker}</td>
                {cols.map((c) => (
                  <td key={c.id} className={`px-cell whitespace-nowrap ${c.numeric ? "num text-right" : c.id === "name" ? "max-w-64 truncate" : "text-muted"}`}>
                    <MetricValue def={c} value={r.values[c.id]} note={r.notes[c.id]} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
