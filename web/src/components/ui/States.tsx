import type { ReactNode } from "react";
import { Button } from "./Button";
import { Figure, type FigureName } from "./Figure";
import { Icon } from "./Icon";

/**
 * An empty state that offers the next action (PLAN.md §4.9): what isn't here, why, and the one
 * thing to do about it. Never a blank panel.
 */
export function EmptyState({
  title,
  children,
  action,
  figure = "basket",
  on = "paper",
}: {
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  /** A small line figure above the words (decoration); the default is a bare basket. */
  figure?: FigureName;
  /** The surface the state sits on, which the figure's plates take. */
  on?: "paper" | "ground";
}) {
  return (
    <div className="border-t border-line px-4 py-6 text-center">
      <Figure name={figure} on={on} className="mx-auto mb-3 w-20" />
      <p className="text-label font-semibold text-ink">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-prose text-label text-ink-soft">{children}</p>}
      {action && <div className="mt-3 flex justify-center">{action}</div>}
    </div>
  );
}

/**
 * An error scoped to the source that failed (PLAN.md §4.9): "Prices didn't load", not a broken
 * page. Everything else on the page keeps working; `onRetry` re-asks only this source.
 */
export function ErrorState({
  source,
  detail,
  onRetry,
  compact = false,
}: {
  /** What failed, in the user's terms: "Prices", "Company data", "The fund's ledger". */
  source: string;
  detail?: ReactNode;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div role="alert" className={`flex items-start gap-2 text-label ${compact ? "" : "border-t-2 border-neg bg-paper px-4 py-3"}`}>
      <Icon name="warning" className="mt-0.5 shrink-0 text-neg" />
      <div className="min-w-0 space-y-1">
        <p className="text-ink">{source} didn&apos;t load.</p>
        {detail && <p className="text-ink-soft">{detail}</p>}
        {onRetry && (
          <Button variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
    </div>
  );
}
