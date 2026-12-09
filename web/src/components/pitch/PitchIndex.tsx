"use client";

import Link from "next/link";
import { useSkyOpen } from "@/components/sky/useSkyActs";
import { PageHeader } from "@/components/ui/PageHeader";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { Surface } from "@/components/ui/Surface";
import { DateText } from "@/components/ui/Type";
import { usePitches } from "@/lib/api/hooks";
import { formatDateTimeEt } from "@/lib/format";
import { SIDE } from "@/lib/pitch";

/** Every pitch, newest first (WT-47). Opening one reads what is stored and never starts a model. */
export function PitchIndex() {
  const q = usePitches();
  const pitches = q.data?.pitches ?? [];
  useSkyOpen(); // each pitch is a card; nothing else on the page carries a figure
  return (
    <main>
      <PageHeader
        photo="pitch-clearing"
        title="Pitches"
        lead="A research report turned into a long or a short case, one slide per part of the argument. Every figure on a slide is the report's, with its source beside it, and the size comes from the fund's mandate."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        {q.error ? (
          <ErrorState source="The list of pitches" onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <div role="status" aria-label="Loading pitches" className="space-y-3">
            <Skeleton shape="block" className="h-20" />
          </div>
        ) : pitches.length === 0 ? (
          <EmptyState
            title="No pitches yet"
            action={
              <Link href="/screener" className="inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand hover:bg-brand/90">
                Find a company in the screener
              </Link>
            }
          >
            A pitch is made from a research report. Open a company&apos;s report and choose Pitch it long or Pitch it short.
          </EmptyState>
        ) : (
          <ul aria-label="Pitches" className="space-y-3">
            {pitches.map((p) => (
              // Each card rises as it enters (MOTION.md §5); with no sky or under reduced motion it is simply shown.
              <Reveal as="li" key={p.id}>
                <Link href={`/pitches/${encodeURIComponent(p.id)}`} className="group block rounded-panel">
                  <Surface kind="card" className="flex flex-wrap items-center gap-x-6 gap-y-1 p-5 transition-colors duration-150 ease-out group-hover:border-line-strong">
                    <span className="font-display text-title font-medium text-ink">
                      {SIDE[p.direction]} <span className="num">{p.ticker}</span>
                    </span>
                    <span className="ml-auto text-meta text-muted">
                      Made <DateText iso={p.created_at}>{formatDateTimeEt(p.created_at)}</DateText>
                    </span>
                  </Surface>
                </Link>
              </Reveal>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
