"use client";

import Link from "next/link";
import { useId, useState, type ReactNode } from "react";
import { NullValue } from "@/components/ui/NullValue";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { Surface } from "@/components/ui/Surface";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useCall, useCalls, useCallStress } from "@/lib/api/hooks";
import { ANSWER_LABEL, byCompany, type Feature, FEATURE_LABEL, FEATURE_MEANS, featureOf, FEATURES, quarterLabel, questions as questionsOf, type StressRead } from "@/lib/calls";
import { describePercentile, formatCount, formatDate, formatFrac, formatRate, formatRateGap } from "@/lib/format";
import { FogChart } from "./FogChart";
import { Transcript } from "./Transcript";

const PER = "per 1,000 words";

function Stat({ title, value, unit, lines }: { title: string; value: ReactNode; unit: string; lines: ReactNode[] }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="rounded-panel border border-line bg-paper p-5 shadow-card">
      <h3 id={id} className="text-label text-ink-soft">
        {title}
      </h3>
      <p className="num mt-2 text-figure-xl font-semibold text-ink">{value}</p>
      <p className="text-meta text-muted">{unit}</p>
      <ul className="mt-3 space-y-1 text-meta text-ink-soft">
        {lines.map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ul>
    </section>
  );
}

/** "Higher than 86% of its 7 earlier calls", or the reason there is no comparison yet. */
function Against({ f, earlier }: { f: StressRead["features"][number] | null; earlier: number }) {
  if (!f || f.percentile === null)
    return (
      <>
        Against its earlier calls: <NullValue note={f?.note} fallbackReason="Needs at least four earlier calls to compare against." />
      </>
    );
  const said = describePercentile(f.percentile, "neutral", `its ${formatCount(earlier)} earlier ${earlier === 1 ? "call" : "calls"}`);
  return <>{said.charAt(0).toUpperCase() + said.slice(1)}.</>;
}

const rate = (f: StressRead["features"][number] | null, fmt: (v: number) => string = formatRate): ReactNode =>
  f && f.rate_per_1000 !== null ? fmt(f.rate_per_1000) : <NullValue note={f?.note} />;

function Stats({ read, asked }: { read: StressRead; asked: number }) {
  const hedgeQa = featureOf(read, "hedging", "qa");
  const hedgePrep = featureOf(read, "hedging", "prepared");
  const hedgeGap = featureOf(read, "hedging", null);
  const toneQa = featureOf(read, "tone_net", "qa");
  const tonePrep = featureOf(read, "tone_net", "prepared");
  const n = read.history_calls;
  const labelled = read.questions?.length ?? 0;
  const count = (label: keyof typeof ANSWER_LABEL) => (read.questions ?? []).filter((q) => q.label === label).length;
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Stat
        title="Hedging in answers"
        value={rate(hedgeQa)}
        unit={`hedging words ${PER} from management, in Q&A`}
        lines={[<>In prepared remarks: <span className="num text-ink">{rate(hedgePrep)}</span></>, <Against key="a" f={hedgeQa} earlier={n} />]}
      />
      <Stat
        title="Answers against the script"
        value={rate(hedgeGap, formatRateGap)}
        unit={`hedging ${PER}, Q&A minus prepared remarks`}
        lines={["Above zero: more hedging once the questions start.", <Against key="a" f={hedgeGap} earlier={n} />]}
      />
      <Stat
        title="Net tone in answers"
        value={rate(toneQa, formatRateGap)}
        unit={`positive minus negative words ${PER}, in Q&A`}
        lines={[<>In prepared remarks: <span className="num text-ink">{rate(tonePrep, formatRateGap)}</span></>, <Against key="a" f={toneQa} earlier={n} />]}
      />
      <Stat
        title="Questions not answered"
        value={read.non_answer_rate !== null ? formatFrac(read.non_answer_rate) : <NullValue note={null} fallbackReason="The questions in this build aren't classified yet. `glint calls eval` writes the labels; reading never calls a model." />}
        unit={`of ${formatCount(asked)} analyst ${asked === 1 ? "question" : "questions"}, deflected or partly answered`}
        lines={
          labelled > 0
            ? [`${formatCount(count("answered"))} answered, ${formatCount(count("partly_answered"))} partly answered, ${formatCount(count("deflected"))} deflected.`]
            : ["Not classified in this build."]
        }
      />
    </div>
  );
}

function CompanyNav({ current, company }: { current: string; company: string }) {
  const calls = useCalls();
  if (calls.error) return <ErrorState compact source="The list of calls" onRetry={() => void calls.refetch()} />;
  if (!calls.data) return <Skeleton shape="line" />;
  const groups = byCompany(calls.data.calls);
  return (
    <nav aria-label="Calls">
      <ul className="space-y-0.5 text-label">
        {groups.map((g) => {
          const open = g.id === company;
          const latest = g.calls.at(-1)!;
          return (
            <li key={g.id}>
              <Link
                href={`/calls/${latest.id}`}
                className={`flex min-h-8 items-center rounded-control px-2.5 transition-colors duration-150 ease-out ${open ? "font-semibold text-ink" : "text-ink-soft hover:bg-dune hover:text-ink"}`}
              >
                {g.name}
              </Link>
              {open && (
                <ul className="mb-2 ml-2.5 flex flex-wrap gap-1 border-l border-line py-1 pl-2.5">
                  {g.calls.map((c) => (
                    <li key={c.id}>
                      <Link
                        href={`/calls/${c.id}`}
                        aria-current={c.id === current ? "page" : undefined}
                        className={`num inline-flex h-7 items-center rounded-control px-2 text-meta ${c.id === current ? "bg-raised font-semibold text-ink ring-1 ring-line-strong" : "text-ink-soft hover:bg-dune"}`}
                      >
                        {quarterLabel(c.quarter)}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/**
 * The call reader (HANDOFF.md §5, mist over evergreens): one fictional call, the stress read's
 * figures, the call drawn as fog and lanes, and the transcript with the read's words marked.
 * Everything here is fictional and labelled (principle 13). Agents never see the read.
 */
export function CallReader({ id }: { id: string }) {
  const call = useCall(id);
  const stress = useCallStress(id);
  const [feature, setFeature] = useState<Feature>("hedging");

  if (call.error) {
    const missing = call.error instanceof ApiError && call.error.status === 404;
    // The API's own words: for an id that isn't a fictional call's (a real ticker, say), it says
    // real companies have no transcripts (principle 13).
    const why = call.error instanceof ApiError ? call.error.body?.message : undefined;
    return (
      <main>
        <PageHeader photo="calls-mist" crumb={<Link href="/calls" className="underline underline-offset-2">Calls</Link>} title={missing ? "No such call" : "Call"} />
        <div className="mx-auto w-full max-w-290 px-4 pb-16 sm:px-10">
          <ErrorState source="This call" detail={missing ? <>There is no call with the id <Id>{id}</Id> in this build.{why ? <> {why.replace(/\.?$/, ".")}</> : null}</> : undefined} onRetry={missing ? undefined : () => void call.refetch()} />
          <p className="mt-4">
            <Link href="/calls" className="text-label text-brand underline underline-offset-2">
              See every call
            </Link>
          </p>
        </div>
      </main>
    );
  }

  const c = call.data?.call;
  const read = stress.data?.read;
  const qs = c ? questionsOf(c, read) : [];
  const management = new Set(c?.participants.filter((p) => p.side === "management").map((p) => p.name));
  const managementTurns = new Set(c?.segments.filter((s) => management.has(s.speaker)).map((s) => s.order));
  const spans = (read?.evidence ?? []).filter((e) => e.feature === feature && managementTurns.has(e.segment_order));

  return (
    <main>
      <PageHeader
        photo="calls-mist"
        crumb={
          <>
            <Link href="/calls" className="underline underline-offset-2">
              Calls
            </Link>
            <Provenance kind="fictional" detail="invented company, people and figures" />
          </>
        }
        title={c ? `${c.company_name}, ${quarterLabel(c.quarter)}` : "Loading the call…"}
        lead={
          c && (
            <>
              Earnings call of <DateText iso={c.call_date}>{formatDate(c.call_date)}</DateText>. How management spoke, measured against the same
              company&apos;s earlier calls. It asks where to look; it doesn&apos;t say what is true.
            </>
          )
        }
      />
      <div className="mx-auto grid w-full max-w-360 gap-8 px-4 pb-16 sm:px-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-[calc(var(--banner-h)+var(--header-h)+1rem)] lg:max-h-[calc(100dvh-var(--banner-h)-var(--header-h)-2rem)] lg:self-start lg:overflow-y-auto">
          <CompanyNav current={id} company={c?.company_id ?? id.replace(/-\d{4}q\d$/, "")} />
        </aside>

        <div className="min-w-0 space-y-10">
          <section aria-labelledby="read-h" className="space-y-4">
            <h2 id="read-h" className="font-display text-title font-medium text-ink">
              The read
            </h2>
            {stress.error ? (
              <ErrorState source="The stress read" detail="The transcript below is still here." onRetry={() => void stress.refetch()} />
            ) : !read ? (
              <div role="status" aria-label="Loading the read" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                {[0, 1, 2, 3].map((k) => (
                  <Skeleton key={k} shape="block" className="h-40" />
                ))}
              </div>
            ) : (
              <>
                <Stats read={read} asked={qs.length} />
                <p className="max-w-160 text-meta text-muted">
                  Counted by word lists, not by a model: <Id>{read.detector_version}</Id>. Rates are per 1,000 words spoken by management. The fund&apos;s
                  agents never see this read.
                </p>
              </>
            )}
          </section>

          <section aria-labelledby="shape-h" className="space-y-4">
            <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
              <div className="min-w-0 flex-1 basis-80">
                <h2 id="shape-h" className="font-display text-title font-medium text-ink">
                  Where it was said
                </h2>
                <p className="mt-1 max-w-160 text-label text-ink-soft">{FEATURE_MEANS[feature]}</p>
              </div>
              <ToggleGroup label="Words to mark" value={feature} onChange={setFeature} options={FEATURES.map((f) => ({ value: f, label: FEATURE_LABEL[f] }))} className="flex-wrap" />
            </div>
            <Surface kind="well" className="rounded-panel p-4 sm:p-6">
              {c ? <FogChart call={c} spans={spans} feature={feature} questions={qs} /> : <Skeleton shape="block" className="h-64" />}
            </Surface>
            {qs.length > 0 && (
              <div>
                <h3 className="text-label font-semibold text-ink">Questions</h3>
                <ol className="mt-2 grid gap-x-8 gap-y-1 text-label sm:grid-cols-2">
                  {qs.map((q) => (
                    <li key={q.order} className="flex items-baseline gap-2">
                      <span className="num w-5 shrink-0 text-right text-muted">{q.number}</span>
                      <a href={`#turn-${q.order}`} className="min-w-0 truncate text-ink-soft underline underline-offset-2 hover:text-ink">
                        {q.analyst}
                        {q.firm && <span className="text-muted">, {q.firm}</span>}
                      </a>
                      <span className="ml-auto shrink-0 text-meta text-ink-soft">{q.label ? ANSWER_LABEL[q.label] : "Not classified"}</span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </section>

          <section aria-labelledby="transcript-h" className="space-y-5">
            <div className="flex flex-wrap items-center gap-3">
              <h2 id="transcript-h" className="font-display text-title font-medium text-ink">
                Transcript
              </h2>
              <Provenance kind="fictional" detail="generated for testing" />
            </div>
            {c ? (
              <Transcript call={c} spans={spans} questions={qs} />
            ) : (
              <div role="status" aria-label="Loading the transcript" className="space-y-3">
                {[0, 1, 2, 3, 4].map((k) => (
                  <Skeleton key={k} shape="line" />
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}
