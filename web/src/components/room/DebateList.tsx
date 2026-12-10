"use client";

import Link from "next/link";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import type { components } from "@/lib/api/types";
import { useListLines } from "@/components/nebula/RoomParts";
import { STATUS_LABEL } from "@/lib/room";
import { byDay, timeEt } from "./session";

type Summary = components["schemas"]["DebateSummary"];
type Status = Summary["status"];

// The dot says the status at a glance; the words beside it say it for everyone (MOTION.md §1.5).
const DOT: Record<Status, string> = {
  awaiting_decision: "bg-hand",
  running: "bg-brand",
  decided: "bg-muted",
  blocked: "bg-caution",
  withheld: "bg-neg",
  no_action: "bg-muted",
};
const SHORT: Record<Status, string> = {
  awaiting_decision: "Waiting for you",
  running: "In progress",
  decided: "Decided",
  blocked: "Blocked by the mandate",
  withheld: "Withheld",
  no_action: "No action",
};

/** Every debate, grouped by day, newest first; the open one is marked. */
export function DebateList({ debates, error, onRetry, current }: { debates: Summary[] | undefined; error: unknown; onRetry: () => void; current: string | null }) {
  const line = useListLines(debates); // holds and no actions say why (WT-69)
  return (
    <nav aria-label="Debates" className="space-y-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-section font-semibold text-ink">Debates</h2>
        <Link href="/fund/room" aria-current={current === null ? "page" : undefined} className="text-label text-brand underline underline-offset-2 aria-[current=page]:text-ink aria-[current=page]:no-underline">
          Start one
        </Link>
      </div>
      {error ? (
        <ErrorState source="The list of debates" onRetry={onRetry} />
      ) : !debates ? (
        <div role="status" aria-label="Loading debates" className="space-y-2">
          <Skeleton shape="line" />
          <Skeleton shape="line" />
        </div>
      ) : debates.length === 0 ? (
        <p className="text-label text-muted">None yet.</p>
      ) : (
        byDay(debates).map((g) => (
          <section key={g.label} aria-label={g.label}>
            <h3 className="text-meta text-muted">{g.label}</h3>
            <ul className="mt-1.5 space-y-0.5">
              {g.items.map((d) => {
                const here = d.id === current;
                return (
                  <li key={d.id}>
                    <Link
                      href={`/fund/room/${d.id}`}
                      aria-current={here ? "page" : undefined}
                      data-debate={d.id}
                      className={`group grid grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-x-2.5 rounded-control px-2.5 py-2 transition-colors duration-150 hover:bg-dune/60 ${here ? "bg-dune ring-1 ring-line-strong" : ""}`}>
                      <span aria-hidden className={`size-2 translate-y-[-1px] self-center rounded-full ${DOT[d.status]}`} />
                      <span className="min-w-0">
                        <span className={`num block text-prose ${here ? "font-semibold text-ink" : "text-ink-soft group-hover:text-ink"}`}>{d.ticker}</span>
                        <span className="block text-meta text-muted" title={STATUS_LABEL[d.status]}>
                          {line(d, SHORT[d.status])}
                        </span>
                      </span>
                      <span className="num text-meta text-muted">{timeEt(d.created_at).replace(" ET", "")}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ))
      )}
    </nav>
  );
}
