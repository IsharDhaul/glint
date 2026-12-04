import type { ReactNode } from "react";

// The three families (PLAN.md §4.9), as components, so a page can't put a number in the words
// face by accident:
// - words: Atkinson Hyperlegible Next (the body default; nothing to wrap);
// - numbers and dates: IBM Plex Sans with tabular figures (Atkinson's slashed zero makes a date
//   look like code);
// - ids: IBM Plex Mono, only for accessions, build ids, XBRL tags and formulas.

/** A figure: Plex Sans, tabular. `crisp` sets it in ink at 600 (ticker-adjacent facts). */
export function Num({ children, crisp = false, className = "" }: { children: ReactNode; crisp?: boolean; className?: string }) {
  return <span className={`num ${crisp ? "font-semibold text-ink" : ""} ${className}`}>{children}</span>;
}

/** A date or time: a <time> element (Plex Sans, tabular) with its machine-readable value. */
export function DateText({ iso, children, className = "" }: { iso: string | null | undefined; children: ReactNode; className?: string }) {
  return (
    <time dateTime={iso ?? undefined} className={className}>
      {children}
    </time>
  );
}

/** An accession number, build id, XBRL tag or formula: Plex Mono at 12px. */
export function Id({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <code className={`font-code text-meta ${className}`}>{children}</code>;
}

/** A ticker: a name matched character by character, so Plex Sans 600 in the brand colour. */
export function Ticker({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`num font-semibold text-brand ${className}`}>{children}</span>;
}
