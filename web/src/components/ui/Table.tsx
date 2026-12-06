import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";

// Table styles for every new table (positions, ledger, comps, watchlists). The screener's
// virtualised ResultsTable keeps its own markup; these match it: Plex Sans tabular figures,
// sentence-case muted headers on dune, hairline rows, numbers right-aligned on the decimal.

/** `scroll={false}` when the caller already wraps the table in its own (focusable) scroller. */
export function Table({ caption, children, className = "", scroll = true }: { caption?: ReactNode; children: ReactNode; className?: string; scroll?: boolean }) {
  return (
    <div className={scroll ? "overflow-x-auto" : undefined}>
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
      className={`h-row border-b border-line bg-dune px-cell text-head font-medium whitespace-nowrap text-muted ${num ? "text-right" : "text-left"} ${className}`}
      {...props}
    />
  );
}

export function Td({ num = false, crisp = false, className = "", ...props }: TdHTMLAttributes<HTMLTableCellElement> & { num?: boolean; crisp?: boolean }) {
  return <td className={`h-row border-b border-line px-cell ${num ? "text-right" : ""} ${crisp ? "font-medium text-ink" : ""} ${className}`} {...props} />;
}

/** A body row: hover on row-hover (opaque, so sticky cells cover what scrolls under). */
export function Tr({ className = "", ...props }: HTMLAttributes<HTMLTableRowElement>) {
  return <tr className={`last:[&>td]:border-b-0 hover:bg-row-hover ${className}`} {...props} />;
}
