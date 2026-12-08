"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { ApiError } from "@/lib/api/client";
import { formatCount, formatUsd } from "@/lib/format";
import { blocker, caution, costView, spentDuring } from "@/lib/generate";
import { useFreshUsage, type useGenerateReport } from "./useGenerateReport";

/** Seconds since this mounted: it is mounted only while a run is going, so each run starts at zero. */
function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const t0 = Date.now();
    const id = setInterval(() => setSeconds(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(id);
  }, []);
  return <span className="num">{formatCount(seconds)} s</span>;
}

/**
 * Ask for the written report (HANDOFF.md §5; WT-53 step 2). The cost is on the page before anything
 * starts: this month's spend against the budget, what the run is capped at, and an estimate only
 * when this person's own earlier reports give one. Pressing "Generate report" asks once more; only
 * "Start the run" calls a model. Opening the page never does. With no key or no budget it says why
 * and, when there is no report at all, offers the plain one (no model, no cost).
 *
 * `sections`: how many sections the report has (a model call each), null while there is no report.
 */
export function GenerateReport({ gen, sections, plain }: { gen: ReturnType<typeof useGenerateReport>; sections: number | null; plain?: { onMake: () => void; pending: boolean } }) {
  const usage = useFreshUsage();
  const [confirming, setConfirming] = useState(false);
  const box = useRef<HTMLElement>(null);
  const focus = (name: "start" | "ask") => box.current?.querySelector<HTMLButtonElement>(`[data-focus="${name}"]`)?.focus();

  useEffect(() => {
    if (confirming) focus("start");
  }, [confirming]);

  const u = usage.data;
  const cost = u ? costView(u, sections) : null;
  const stop = u ? blocker(u) : null;
  const warn = u && !stop ? caution(u, sections) : null;
  const ranFor = gen.isDone ? spentDuring(gen.before, u) : null;

  // The meter is read again at the press, so the cost reported afterwards is this run's alone.
  const begin = async () => {
    const fresh = (await usage.refetch()).data;
    setConfirming(false);
    gen.start(fresh ?? usage.data);
  };

  return (
    <section ref={box} aria-labelledby="generate-h" className="space-y-3 rounded-panel border border-line bg-paper p-5 shadow-card">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 id="generate-h" className="font-display text-title font-medium text-ink">
          Write the narrative
        </h2>
        <Provenance kind="illustrative" detail="Nebula writes the prose, over figures from filings" />
      </div>
      <p className="text-label text-ink-soft">
        Nebula writes each section from the sourced figures. A number in its prose has to be one of those figures; a section that breaks that rule stays plain. Opening this page never starts it.
      </p>

      {usage.error ? (
        <ErrorState source="Model spend" detail="The report below is unaffected." onRetry={() => void usage.refetch()} />
      ) : !cost || !u ? (
        <Skeleton shape="block" className="h-16" />
      ) : (
        <dl className="grid gap-x-8 gap-y-1 text-label sm:grid-cols-[auto_1fr]">
          <dt className="text-muted">Spent this month</dt>
          <dd className="num text-ink" data-testid="spent">
            {formatUsd(cost.spent)} of {formatUsd(cost.budget)}
          </dd>
          <dt className="text-muted">This run stops at</dt>
          <dd className="num text-ink">{formatUsd(cost.runCap)}</dd>
          <dt className="text-muted">Estimate</dt>
          <dd className="text-ink" data-testid="estimate">
            {cost.estimate !== null ? (
              <>
                <span className="num font-semibold">about {formatUsd(cost.estimate)}</span>, the average of {formatCount(cost.sectionCalls)} earlier section {cost.sectionCalls === 1 ? "call" : "calls"} this month (cheaper cached calls included, so a first run can cost more) × {formatCount(sections ?? 0)} sections
              </>
            ) : cost.perSection !== null ? (
              <>One call per section; no report to count the sections of yet. The run stops at {formatUsd(cost.runCap)}.</>
            ) : (
              <>No report was written this month, so there is no cost on record to base an estimate on. The run stops at {formatUsd(cost.runCap)}.</>
            )}
          </dd>
        </dl>
      )}

      {stop && (
        <p role="note" data-testid="blocked" className="rounded-control bg-caution-wash px-3 py-2 text-label text-caution">
          {stop.text}
        </p>
      )}

      {warn && (
        <p role="note" data-testid="caution" className="rounded-control bg-caution-wash px-3 py-2 text-label text-caution">
          {warn}
        </p>
      )}

      {gen.isRunning ? (
        <p role="status" className="text-label text-ink">
          {gen.job?.status === "queued" ? "Queued" : "Writing"} · <Elapsed />. The server doesn&apos;t say how far along it is; the sections arrive together.
        </p>
      ) : confirming ? (
        <div role="group" aria-label="Confirm the run" className="space-y-2 rounded-control border border-hand/60 p-3">
          <p className="text-label text-ink">
            This asks Nebula, which calls a model charged to your key{cost?.estimate != null ? <>: about <span className="num font-semibold">{formatUsd(cost.estimate)}</span>,</> : ","} never more than <span className="num font-semibold">{formatUsd(cost?.runCap ?? 0)}</span>.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button data-focus="start" variant="primary" onClick={() => void begin()}>
              Start the run
            </Button>
            <Button
              onClick={() => {
                setConfirming(false);
                requestAnimationFrame(() => focus("ask"));
              }}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button data-focus="ask" variant="primary" disabled={!u || stop !== null || gen.isRunning} onClick={() => setConfirming(true)}>
            Generate report
          </Button>
          {plain && stop !== null && (
            <Button disabled={plain.pending} onClick={plain.onMake}>
              {plain.pending ? "Making the report" : "Make the plain report instead"}
            </Button>
          )}
        </div>
      )}

      {gen.isDone && (
        <p role="status" className="text-label text-ink" data-testid="done">
          The report was written{ranFor !== null ? <>; it cost <span className="num font-semibold">{formatUsd(ranFor)}</span>.</> : "."}
        </p>
      )}
      {gen.error && !gen.isRunning && (
        <p role="alert" className="text-label text-neg">
          {gen.error instanceof ApiError ? gen.error.message : gen.error instanceof Error ? gen.error.message : "The report wasn't written. Try again."}
        </p>
      )}
    </section>
  );
}
