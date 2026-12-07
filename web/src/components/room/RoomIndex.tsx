"use client";

import Link from "next/link";
import { PageHeader } from "@/components/ui/PageHeader";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { Surface } from "@/components/ui/Surface";
import { DateText } from "@/components/ui/Type";
import { useDebates } from "@/lib/api/hooks";
import { formatDateTimeEt } from "@/lib/format";
import { STATUS_LABEL } from "@/lib/room";

/** Every debate, newest first (WT-48). Opening one never starts a model. */
export function RoomIndex() {
  const q = useDebates();
  const debates = q.data?.debates ?? [];
  return (
    <main>
      <PageHeader
        photo="room-mushrooms"
        crumb={
          <Link href="/fund" className="underline underline-offset-2">
            Your fund
          </Link>
        }
        title="Agent room"
        lead="Where a trade is argued before it reaches you. The analyst proposes, the risk manager pushes back, the portfolio manager sizes; code checks the mandate between turns. Every order needs your approval. Paper money only."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        {q.error ? (
          <ErrorState
            source="The list of debates"
            onRetry={() => void q.refetch()}
          />
        ) : !q.data ? (
          <div role="status" aria-label="Loading debates" className="space-y-3">
            <Skeleton shape="block" className="h-20" />
          </div>
        ) : debates.length === 0 ? (
          <EmptyState title="No debates yet">
            Run glint fund run to have the agents debate the candidates from
            your saved screens. It costs model money, capped per run.
          </EmptyState>
        ) : (
          <ul aria-label="Debates" className="space-y-3">
            {debates.map((d) => (
              <li key={d.id}>
                <Link
                  href={`/fund/room/${d.id}`}
                  className="group block rounded-panel"
                >
                  <Surface
                    kind="card"
                    className="flex flex-wrap items-center gap-x-6 gap-y-1 p-5 transition-colors duration-150 ease-out group-hover:border-line-strong"
                  >
                    <span className="num font-display text-title font-medium text-ink">
                      {d.ticker}
                    </span>
                    <span
                      className={`text-label ${d.status === "awaiting_decision" ? "font-semibold text-ink" : "text-ink-soft"}`}
                    >
                      {STATUS_LABEL[d.status]}
                    </span>
                    <span className="ml-auto text-meta text-muted">
                      Opened{" "}
                      <DateText iso={d.created_at}>
                        {formatDateTimeEt(d.created_at)}
                      </DateText>
                    </span>
                  </Surface>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
