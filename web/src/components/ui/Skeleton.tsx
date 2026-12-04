// Skeletons shaped like what's coming (PLAN.md §4.9): a line of text, a figure, a block, a table
// or a chart. The sheen stops under reduced motion (globals.css). Decorative: the container that
// is loading carries aria-busy and a name; skeletons themselves are hidden from screen readers.

type Shape = "line" | "figure" | "block" | "chart";

const H: Record<Shape, string> = { line: "h-3", figure: "h-7", block: "h-24", chart: "h-48" };

export function Skeleton({ shape = "line", width = "100%", className = "" }: { shape?: Shape; width?: string; className?: string }) {
  return <span aria-hidden className={`skeleton block rounded-control ${H[shape]} ${className}`} style={{ width }} />;
}

/** A table that hasn't loaded: a header band and `rows` rows of cells, as wide as the real one. */
export function TableSkeleton({ rows = 5, cols = 4, label }: { rows?: number; cols?: number; label: string }) {
  return (
    <div role="status" aria-busy="true" aria-label={label} className="space-y-0">
      <div className="h-row rounded-control bg-dune" />
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="flex h-row items-center gap-4 border-b border-line px-cell">
          {Array.from({ length: cols }, (_, c) => (
            <Skeleton key={c} width={c === 0 ? "18%" : `${12 + ((r * 7 + c * 5) % 10)}%`} className={c > 0 ? "ml-auto" : ""} />
          ))}
        </div>
      ))}
    </div>
  );
}
