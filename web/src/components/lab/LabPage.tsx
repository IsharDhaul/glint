"use client";

import { useSkyOpen } from "@/components/sky/useSkyActs";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode, useRef } from "react";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { PageHeader } from "@/components/ui/PageHeader";
import { PreviewFrame } from "@/components/ui/PreviewFrame";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { Surface } from "@/components/ui/Surface";
import { DateText } from "@/components/ui/Type";
import type { LedgerEvent } from "@/lib/fund";
import { formatCount, formatDate, formatFrac, formatUsd } from "@/lib/format";
import { debateSteps, digestDays, opening, type Usage, writtenSections } from "@/lib/lab";
import type { Report } from "@/lib/research";
import { citedText, type Debate, ROLE_LABEL, type Role, stageLabel, turnHeadline, turnView } from "@/lib/room";

const ROLE_EDGE: Record<Role, string> = { analyst: "border-l-agent-analyst", risk: "border-l-agent-risk", pm: "border-l-agent-pm" };
const STATIC = { staleTime: Infinity } as const;

type LabSample = { written_report: { report: Report }; written_report_usage: Usage };
type RoomSample = { debate: Record<string, { debate: Debate }>; usage: Usage };

// The recordings ship with the app (they are the engine's own, written by `make synthetic`), so
// the Lab replays the same samples against a real engine as in mock mode. No request is made.
const useLabSample = () => useQuery({ queryKey: ["lab-sample", "report"], queryFn: async () => (await import("../../../mocks/lab.json")).default as unknown as LabSample, ...STATIC });
const useRoomSample = () => useQuery({ queryKey: ["lab-sample", "room"], queryFn: async () => (await import("../../../mocks/room.json")).default as unknown as RoomSample, ...STATIC });
const useLedgerSample = () => useQuery({ queryKey: ["lab-sample", "ledger"], queryFn: async () => (await import("../../../mocks/fund_ledger.json")).default.events as unknown as LedgerEvent[], ...STATIC });

/**
 * One preview: what it is and, under `list.heading`, where it is now (shipped) or what it still
 * needs (to come) on the left, the replay on the right. It rises as it enters (MOTION.md §5).
 * `primary` is the one preview the sky points at: the first.
 */
function Preview({ id, title, status, children, list, about, primary = false }: { id: string; title: string; status: string; about: ReactNode; list: { heading: string; items: ReactNode[] }; primary?: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useSkyFocus(box, { rail: false, disabled: !primary }); // no rail outside Home
  return (
    <Reveal as="section" aria-labelledby={id} className="border-t border-line py-12">
      <div ref={box} className="grid gap-x-12 gap-y-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <div>
        <p className="text-meta font-semibold text-brand">{status}</p>
        <h2 id={id} className="mt-1 font-display text-title font-medium text-ink">
          {title}
        </h2>
        <div className="mt-2 space-y-2 text-label text-ink-soft">{about}</div>
        <h3 className="mt-5 text-label font-semibold text-ink">{list.heading}</h3>
        <ul className="mt-1.5 list-disc space-y-1 pl-5 text-label text-ink-soft">
          {list.items.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      </div>
      <Surface kind="lift" className="min-w-0 self-start p-5 sm:p-6">
        {children}
      </Surface>
      </div>
    </Reveal>
  );
}

const Loading = ({ label }: { label: string }) => (
  <div role="status" aria-label={label}>
    <Skeleton shape="block" className="h-72" />
  </div>
);

/** Asking for a written report: the cost up front, then each section as it is written and checked. */
function ReportPreview() {
  const q = useLabSample();
  if (!q.data) return <Loading label="Loading the recorded report" />;
  const report = q.data.written_report.report;
  const usage = q.data.written_report_usage;
  const sections = writtenSections(report);
  // Step 0 is the ask; then one step per section; the last step adds the check and the bill.
  const steps = sections.length + 2;
  return (
    <PreviewFrame kind="illustrative" detail={`a recorded report about ${report.ticker}, a synthetic company`} steps={steps} stepMs={2400}>
      {(step) => {
        const written = Math.min(step, sections.length);
        const current = written > 0 ? sections[written - 1]! : null;
        const done = step === steps - 1;
        return (
          <div className="grid min-h-80 gap-5 sm:grid-cols-[11rem_minmax(0,1fr)]">
            <ol aria-label="Sections of the report" className="space-y-1.5 text-label">
              {sections.map((s, i) => (
                <li key={s.key} data-written={i < written} className={`flex items-center gap-2 ${i < written ? "text-ink" : "text-muted"}`}>
                  <span aria-hidden className={`size-2 rounded-full ${i < written ? "bg-brand" : "ring-1 ring-line-strong"}`} />
                  {s.title}
                  <span className="sr-only">{i < written ? ", written" : ", not written yet"}</span>
                </li>
              ))}
            </ol>
            <div className="min-w-0">
              {current === null ? (
                <div>
                  <p className="font-display text-figure text-ink">Write the report for {report.ticker}</p>
                  <p className="mt-2 text-label text-ink-soft">
                    About <span className="num font-semibold text-ink">{formatUsd(usage.spent_usd)}</span> for {formatCount(usage.calls)} calls to Nebula, from a monthly budget of {formatUsd(usage.monthly_budget_usd)}. Nothing is spent until you ask.
                  </p>
                  <p aria-hidden className="mt-4 inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand">
                    Write it
                  </p>
                </div>
              ) : (
                <div>
                  <h3 className="font-display text-figure font-medium text-ink">{current.title}</h3>
                  <p className="mt-2 text-prose text-ink-soft">{opening(current)}</p>
                </div>
              )}
              {done && report.grounding && (
                <p className="mt-4 border-t border-line pt-3 text-meta text-ink-soft">
                  Checked: every number in these words is one of the report&apos;s {formatCount(report.claims.length)} figures ({report.grounding.passed ? `passed on attempt ${formatCount(report.grounding.attempts)}` : "failed, so the plain view is shown"}). Cost{" "}
                  <span className="num font-semibold text-ink">{formatUsd(usage.spent_usd)}</span>.
                </p>
              )}
            </div>
          </div>
        );
      }}
    </PreviewFrame>
  );
}

/** Starting a debate from the page: each turn and each mandate check as it arrives. */
function DebatePreview() {
  const q = useRoomSample();
  if (!q.data) return <Loading label="Loading the recorded debate" />;
  const debate = Object.values(q.data.debate)[0]!.debate;
  const steps = debateSteps(debate);
  return (
    <PreviewFrame kind="illustrative" detail={`a recorded debate about ${debate.ticker}, a synthetic company`} steps={steps.length + 1} stepMs={2000}>
      {(step) => (
        <div className="min-h-80">
          <ol aria-label="The debate so far" className="space-y-2.5">
            {steps.slice(0, step).map((s, i) =>
              s.kind === "turn" ? (
                <li key={i} className={`rounded-control border-l-2 bg-paper px-4 py-2.5 ${ROLE_EDGE[s.turn.agent]}`}>
                  <p className="text-meta text-muted">{ROLE_LABEL[s.turn.agent]}</p>
                  <p className="font-semibold text-ink">{turnHeadline(s.turn, s.nth)}</p>
                  <p className="text-meta text-ink-soft">{citedText(turnView(s.turn).cited.length)}</p>
                </li>
              ) : (
                <li key={i} className="flex items-center gap-2 px-4 text-meta text-ink-soft">
                  <span aria-hidden className={`size-2 rounded-full ${s.check.passed ? "bg-pos" : "bg-neg"}`} />
                  Mandate check, {stageLabel(s.check).toLowerCase()}: {s.check.passed ? "within every limit" : "over a limit"}, up to <span className="num font-semibold text-ink">{formatFrac(s.check.max_size)}</span> of the fund
                </li>
              ),
            )}
          </ol>
          {step === 0 && (
            <div>
              <p className="font-display text-figure text-ink">Debate {debate.ticker}</p>
              <p className="mt-2 text-label text-ink-soft">
                About <span className="num font-semibold text-ink">{formatUsd(q.data.usage.spent_usd)}</span> for {formatCount(q.data.usage.calls)} calls to Nebula. The mandate is checked in code after every proposal.
              </p>
              <p aria-hidden className="mt-4 inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand">
                Start the debate
              </p>
            </div>
          )}
          {step === steps.length && <p className="mt-4 border-t border-line pt-3 text-label font-semibold text-ink">Waiting for your decision.</p>}
        </div>
      )}
    </PreviewFrame>
  );
}

/** The daily digest: what the fund did on each day something happened, in the ledger's own sentences. */
function DigestPreview() {
  const q = useLedgerSample();
  if (!q.data) return <Loading label="Loading the sample ledger" />;
  const days = digestDays(q.data);
  return (
    <PreviewFrame kind="illustrative" detail="the sample fund's recorded ledger, synthetic companies" steps={days.length} stepMs={2600}>
      {(step) => {
        const day = days[step]!;
        return (
          <div className="min-h-80">
            <p className="text-meta text-muted">
              Digest {formatCount(step + 1)} of {formatCount(days.length)}
            </p>
            <h3 className="font-display text-figure font-medium text-ink">
              <DateText iso={day.session}>{formatDate(day.session)}</DateText>
            </h3>
            <ul aria-label="What the fund did" className="mt-3 space-y-1.5 text-label text-ink-soft">
              {day.lines.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
            {day.value && <p className="mt-4 border-t border-line pt-3 text-label font-semibold text-ink">{day.value}</p>}
          </div>
        );
      }}
    </PreviewFrame>
  );
}

/**
 * The Lab (HANDOFF.md §5, motion rule 3): previews of what shipped lately and what is being built
 * next, each replaying a recording the engine made. A shipped preview says where it is now. Nothing here is live: no model is called, no order is placed and
 * no figure describes a real company. Each replay carries its label, runs only while on screen,
 * can be paused and stops after three loops; reduced motion shows the final frame.
 */
export function LabPage() {
  useSkyOpen(); // every figure is inside a preview panel, which is a lifted surface
  return (
    <main>
      <PageHeader
        photo="lab"
        title="Lab"
        lead="What shipped lately and what is being built next, shown on recordings. Nothing here is live: no model is called, no order is placed, and the companies are synthetic."
      />
      <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
        <Preview
          id="lab-report"
          primary
          status="Built"
          title="Ask for a written report from the page"
          about={
            <>
              <p>A report opens in its plain view: every figure with its source, no prose. On a company&apos;s research page, Write the narrative has Nebula write it, and shows the cost before anything is spent.</p>
              <p>
                This replays a report the engine recorded. Each section is written over the report&apos;s own figures, then checked: a number in the words that isn&apos;t one of those figures fails the check, and the plain view is shown instead.
              </p>
            </>
          }
          list={{
            heading: "Where it is",
            items: [
              "On each company's research page, under Write the narrative",
              "This month's spend, what the run stops at and, once you have written reports, an estimate, all before you ask; only Start the run calls a model",
              "It needs an API key and a budget on your machine; without them the page says why and offers the plain report",
            ],
          }}
        >
          <ReportPreview />
        </Preview>
        <Preview
          id="lab-debate"
          status="Built"
          title="Start a debate from the page"
          about={
            <>
              <p>
                The <Link href="/fund/room" className="text-brand underline underline-offset-2">agent room</Link> starts a debate on the company you name, with the month&apos;s model spend shown first, and shows each turn as it arrives.
              </p>
              <p>This replays a recorded debate as it would arrive: the analyst proposes, the mandate is checked in code, the risk manager answers, the portfolio manager sizes it, and it waits for you.</p>
            </>
          }
          list={{
            heading: "Where it is",
            items: [
              <>
                In the <Link href="/fund/room" className="text-brand underline underline-offset-2">agent room</Link>, under Start a debate
              </>,
              "This month's model spend and the cap on one run, shown before you start",
              "Turns and mandate checks arriving over the engine's event stream",
            ],
          }}
        >
          <DebatePreview />
        </Preview>
        <Preview
          id="lab-digest"
          status="Later"
          title="A daily digest when the agents run on their own"
          about={
            <>
              <p>Letting the agents trade without your approval is earned, and the gate isn&apos;t built. When it is, each day they act ends with a digest of what they did.</p>
              <p>This replays the sample fund&apos;s ledger, one day at a time, in the ledger&apos;s own sentences. It only shows days when something happened.</p>
            </>
          }
          list={{ heading: "Before it ships", items: ["The gate itself, checked in code on every run", "Kill switches: one manual, and automatic ones for a drawdown, failed checks, stale data and the budget", "A scheduled run after the morning refresh"] }}
        >
          <DigestPreview />
        </Preview>
        <section aria-labelledby="lab-shipped" className="border-t border-line py-12">
          <h2 id="lab-shipped" className="font-display text-title font-medium text-ink">
            Also built, with nothing recorded to show here
          </h2>
          <ul className="mt-3 max-w-prose list-disc space-y-1.5 pl-5 text-label text-ink-soft">
            <li>
              The pitch in words: <code className="font-code">glint pitch TICKER</code> has Nebula write the thesis, variant view, catalysts, risks and what would change our mind over the report&apos;s figures, checked the same way. A pitch page shows those words labelled as a model&apos;s; a pitch made from the page has figures only.
            </li>
            <li>
              Renaming, exporting and importing saved screens, and a note on each watchlist company, on <Link href="/saved" className="text-brand underline underline-offset-2">Saved</Link>.
            </li>
          </ul>
        </section>
        <section aria-labelledby="lab-also" className="border-t border-line py-12">
          <h2 id="lab-also" className="font-display text-title font-medium text-ink">
            Also planned, with nothing recorded to show yet
          </h2>
          <ul className="mt-3 max-w-prose list-disc space-y-1.5 pl-5 text-label text-ink-soft">
            <li>A valuation range on the pitch, once Glint computes a low and a high for each method.</li>
          </ul>
        </section>
      </div>
    </main>
  );
}
