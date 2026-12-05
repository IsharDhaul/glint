import { useId, type ReactNode } from "react";

/**
 * The panel: Almanac's printed sheet, paper laid on the ground with a firm rule at its head and no
 * box or shadow (docs/DESIGN.md). Its header carries a title, an
 * optional provenance label or note, actions on the right, and a slot for a drag handle when the
 * panel sits in a rearrangeable grid. The panel is a region named by its title.
 */
export function Panel({
  title,
  meta,
  actions,
  handle,
  children,
  className = "",
  as: Tag = "section",
}: {
  title?: ReactNode;
  /** Beside the title: a Provenance label, or a short note ("counts from build"). */
  meta?: ReactNode;
  actions?: ReactNode;
  /** A drag handle (charts/DragGrid passes one). */
  handle?: ReactNode;
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "article";
}) {
  const id = useId();
  return (
    <Tag aria-labelledby={title ? id : undefined} className={`border-t-2 border-rule bg-paper p-4 ${className}`}>
      {(title || meta || actions || handle) && (
        <header className="mb-3 flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
          {title && (
            <h2 id={id} className="text-section font-semibold text-ink">
              {title}
            </h2>
          )}
          {meta}
          {(actions || handle) && (
            <div className="ml-auto flex items-center gap-1">
              {actions}
              {handle}
            </div>
          )}
        </header>
      )}
      {children}
    </Tag>
  );
}

/** A row of headline figures (NAV, return, drawdown…), each a value over its label. */
export function KpiStrip({ items }: { items: { label: ReactNode; value: ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-2 border-t-2 border-rule bg-paper sm:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]">
      {items.map((k, i) => (
        // The label is read first (dt before dd); the value shows on top.
        <div key={i} className="flex flex-col-reverse border-line px-4 py-3 not-first:border-l max-sm:nth-[odd]:border-l-0 max-sm:nth-[n+3]:border-t">
          <dt className="text-meta text-muted">{k.label}</dt>
          <dd className="num text-figure font-semibold text-ink">{k.value}</dd>
        </div>
      ))}
    </dl>
  );
}
