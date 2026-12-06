"use client";

import Link from "next/link";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { Surface } from "@/components/ui/Surface";
import { useCalls } from "@/lib/api/hooks";
import { byCompany, quarterLabel } from "@/lib/calls";
import { formatCount } from "@/lib/format";

/** Every fictional company and its calls (WT-46). Real companies have no transcript source yet. */
export function CallIndex() {
  const calls = useCalls();
  const groups = calls.data ? byCompany(calls.data.calls) : [];
  return (
    <main>
      <PageHeader
        photo="calls-mist"
        crumb={<Provenance kind="fictional" detail="invented companies, people and figures" />}
        title="Calls"
        lead="Earnings calls read for how management speaks: hedging, tone, and questions left unanswered. These calls are fictional, written to test the reader. Real companies have no transcript source yet."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        {calls.error ? (
          <ErrorState source="The list of calls" onRetry={() => void calls.refetch()} />
        ) : !calls.data ? (
          <div role="status" aria-label="Loading calls" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((k) => (
              <Skeleton key={k} shape="block" className="h-32" />
            ))}
          </div>
        ) : groups.length === 0 ? (
          <EmptyState title="No calls in this build">Run glint calls synth to write the fictional transcripts, then glint refresh.</EmptyState>
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {groups.map((g) => (
              <li key={g.id}>
                <Surface as="section" kind="card" className="h-full p-5">
                  <h2 className="font-display text-title font-medium text-ink">
                    <Link href={`/calls/${g.calls.at(-1)!.id}`} className="underline-offset-4 hover:underline">
                      {g.name}
                    </Link>
                  </h2>
                  <p className="mt-1 text-meta text-muted">
                    {formatCount(g.calls.length)} {g.calls.length === 1 ? "call" : "calls"}; the name opens the latest
                  </p>
                  <ul className="mt-3 flex flex-wrap gap-1.5">
                    {g.calls.map((c) => (
                      <li key={c.id}>
                        <Link href={`/calls/${c.id}`} className="num inline-flex h-7 items-center rounded-control px-2 text-meta text-ink-soft ring-1 ring-line hover:bg-dune hover:text-ink">
                          {quarterLabel(c.quarter)}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </Surface>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
