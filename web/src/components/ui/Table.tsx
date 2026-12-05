import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";

// Table styles for every new table (positions, ledger, comps, watchlists). The screener's
// virtualised ResultsTable keeps its own markup; these match it (Almanac): sentence-case muted
// headers over a firm 2px rule, hairline rows, figures in Plex Mono right-aligned on the decimal.

export function Table({ caption, children, className = "" }: { caption?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className="overflow-x-auto">
      <table className={`w-full border-collapse text-cell text-ink-soft ${className}`}>
        {caption && <caption className="sr-only">{caption}</caption>}
        {children}
      </table>
    </div>
  );
}

export function Th({ num = false, className = "", ...props }: ThHTMLAttributes<HTMLTableCellElement> & { num?: boolean }) {
  return (
    <th
      scope={props.scope ?? "col"}
      className={`h-row border-b-2 border-rule bg-paper px-cell text-head font-medium whitespace-nowrap text-muted ${num ? "text-right" : "text-left"} ${className}`}
      {...props}
    />
  );
}

export function Td({ num = false, crisp = false, className = "", ...props }: TdHTMLAttributes<HTMLTableCellElement> & { num?: boolean; crisp?: boolean }) {
  return <td className={`h-row border-b border-line px-cell ${num ? "num text-right" : ""} ${crisp ? "font-medium text-ink" : ""} ${className}`} {...props} />;
}

/** A body row: hover on row-hover (opaque, so sticky cells cover what scrolls under). */
export function Tr({ className = "", ...props }: HTMLAttributes<HTMLTableRowElement>) {
  return <tr className={`last:[&>td]:border-b-0 hover:bg-row-hover ${className}`} {...props} />;
}
