"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { apiBaseUrl, isMockMode } from "@/lib/api/config";
import { useCompany, useMakePitch, useMetrics, usePitch, usePitches, useReport } from "@/lib/api/hooks";
import { formatCount, formatDateTimeEt } from "@/lib/format";
import { shownName } from "@/lib/names";
import { type Direction, otherSide, type Pitch, SIDE, sizingLines, type Slide, slide, slideCount } from "@/lib/pitch";
import { claimLabel, claimSource, claimValue, isAssumption, type Report } from "@/lib/research";

type Names = ReadonlyMap<string, { name: string }>;
const SIDES = [
  { value: "long", label: "Long" },
  { value: "short", label: "Short" },
] as const;
const DISCLAIMER = "Educational tool. Not investment advice. Paper money only.";

/** One slide, 16:9 from the tablet up. It holds the report's figures and nothing a model wrote unless the pitch has prose. */
function SlideCard({ s, pitch, nth, of, names }: { s: Slide; pitch: Pitch; nth: number; of: number; names: Names }) {
  const id = useId();
  const sizing = s.section.key === "sizing";
  return (
    <article aria-labelledby={id} aria-roledescription="slide" data-slide={s.section.key} className="flex w-full max-w-240 flex-col rounded-panel bg-paper p-6 shadow-card ring-1 ring-line sm:aspect-video sm:p-10">
      <p className="text-meta text-muted">
        {SIDE[pitch.direction]} <span className="num">{pitch.ticker}</span>, slide {formatCount(nth)} of {formatCount(of)}
      </p>
      <h2 id={id} className="mt-1 font-display text-title font-medium text-ink sm:text-headline">
        {s.section.title}
      </h2>
      {s.section.text?.split(/\n{2,}/).map((para, i) => (
        <p key={i} className="mt-3 max-w-160 font-display text-report text-ink-soft">
          {para}
        </p>
      ))}
      {sizing ? (
        <div className="mt-5 max-w-160 space-y-2">
          {sizingLines(pitch).map((line, i) => (
            <p key={line} className={i === 0 ? "font-display text-title text-ink" : "text-label text-ink-soft"}>
              {line}
            </p>
          ))}
        </div>
      ) : s.shown.length > 0 ? (
        <ul aria-label={`${s.section.title}: figures`} className="mt-5 grid grid-cols-2 gap-x-8 gap-y-5 lg:grid-cols-3">
          {s.shown.map((c) => (
            <li key={c.id} className="min-w-0">
              <p className="text-meta text-muted">{claimLabel(c, names)}</p>
              <p className="num text-figure font-semibold text-ink sm:text-title">{claimValue(c)}</p>
            </li>
          ))}
        </ul>
      ) : (
        !s.section.text && <p className="mt-5 max-w-140 text-label text-ink-soft">Nothing on this slide yet. It is an argument rather than a figure, and this pitch was made without a model, so there are no words here.</p>
      )}
      <p className="mt-auto pt-6 text-meta text-muted">{DISCLAIMER}</p>
    </article>
  );
}

/** Where every number on the slide comes from, then the size and what this pitch was made from. */
function Inspector({ s, pitch, report, names }: { s: Slide; pitch: Pitch; report: Report; names: Names }) {
  const reportHref = `/research/${encodeURIComponent(pitch.ticker)}`;
  return (
    <aside aria-label="Sources and sizing" className="space-y-6 text-label">
      <section aria-labelledby="pitch-sources-h">
        <h2 id="pitch-sources-h" className="text-label font-semibold text-ink">
          Sources on this slide
        </h2>
        {s.section.key === "sizing" ? (
          <p className="mt-2 text-ink-soft">The size on this slide is worked out by the limit checker from the fund&apos;s mandate and its holdings at the last session. No model sets it.</p>
        ) : s.shown.length === 0 ? (
          <p className="mt-2 text-ink-soft">This slide shows no figures.</p>
        ) : (
          <ul aria-label="Sources on this slide" className="mt-2 divide-y divide-line border-y border-line">
            {s.shown.map((c) => (
              <li key={c.id} className="py-2">
                <p className="flex justify-between gap-3">
                  <span className="text-ink-soft">{claimLabel(c, names)}</span>
                  <span className="num font-semibold text-ink">{claimValue(c)}</span>
                </p>
                <p className="mt-0.5 text-meta text-muted">
                  {claimSource(c)}
                  {c.accession && (
                    <>
                      , accession <Id>{c.accession}</Id>
                    </>
                  )}
                </p>
                {isAssumption(c) && <p className="mt-1 inline-block rounded-control bg-caution-wash px-1.5 py-0.5 text-meta text-caution">A choice, not a fact</p>}
              </li>
            ))}
          </ul>
        )}
        {s.more > 0 && (
          <p className="mt-2 text-meta text-muted">
            {formatCount(s.more)} more {s.more === 1 ? "figure" : "figures"} for this part of the case in{" "}
            <Link href={reportHref} className="text-brand underline underline-offset-2">
              the report
            </Link>
            .
          </p>
        )}
      </section>
      <section aria-labelledby="pitch-sizing-h">
        <h2 id="pitch-sizing-h" className="text-label font-semibold text-ink">
          Sizing, from the mandate
        </h2>
        <div className="mt-2 space-y-1.5 text-ink-soft">
          {sizingLines(pitch).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      </section>
      <section aria-labelledby="pitch-about-h" className="space-y-1.5 text-meta text-muted">
        <h2 id="pitch-about-h" className="text-label font-semibold text-ink">
          About this pitch
        </h2>
        <p>
          Made <DateText iso={pitch.created_at}>{formatDateTimeEt(pitch.created_at)}</DateText> from report <Id>{pitch.report_id}</Id>, build <Id>{report.build_id}</Id>.
        </p>
        <p>
          Pitch <Id>{pitch.id}</Id>
          {pitch.prompt_version && (
            <>
              , prompt <Id>{pitch.prompt_version}</Id>
            </>
          )}
          .
        </p>
        <p>A pitch argues a case; only the fund&apos;s agents decide, inside the mandate.</p>
      </section>
    </aside>
  );
}

/**
 * The pitch canvas (HANDOFF.md §5): a slide strip, the slide on a dotted canvas, and a panel
 * with the source of every number on that slide and the size from the mandate. Long or Short
 * switches to the other side of the same report, making it if it doesn't exist yet. Opening the
 * page reads what is stored: no model is called here or when a pitch is made.
 */
export function PitchCanvas({ id }: { id: string }) {
  const router = useRouter();
  const q = usePitch(id);
  const pitch = q.data?.pitch ?? null;
  const reportQ = useReport(pitch?.report_id);
  const report = reportQ.data?.report ?? null;
  const pitches = usePitches();
  const metrics = useMetrics();
  const company = useCompany(pitch?.ticker ?? null);
  const make = useMakePitch();
  const names = useMemo<Names>(() => new Map((metrics.data?.metrics ?? []).map((m) => [m.id, m])), [metrics.data]);
  const slides = useMemo(() => (pitch && report ? pitch.sections.map((s) => slide(s, report)) : []), [pitch, report]);
  const [at, setAt] = useState(0);
  const current = slides[Math.min(at, Math.max(slides.length - 1, 0))];
  const stage = useRef<HTMLDivElement>(null);
  const missing = q.error instanceof ApiError && q.error.status === 404;
  const c = company.data?.company;

  // Left and right move between slides, on the page and while presenting.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (e.metaKey || e.ctrlKey || e.altKey || el?.closest("input, textarea, select, [contenteditable], [role=dialog], [role=group], [role=radiogroup]")) return;
      if (e.key === "ArrowRight") setAt((n) => Math.min(n + 1, slides.length - 1));
      else if (e.key === "ArrowLeft") setAt((n) => Math.max(n - 1, 0));
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [slides.length]);

  const switchSide = (direction: Direction) => {
    if (!pitch || direction === pitch.direction || make.isPending) return;
    const other = otherSide(pitches.data?.pitches ?? [], pitch);
    if (other) return router.push(`/pitches/${encodeURIComponent(other.id)}`);
    make.mutate(
      { report_id: pitch.report_id, direction },
      {
        onSuccess: (res) => router.push(`/pitches/${encodeURIComponent(res.pitch.id)}`),
        onError: (e) => notify(`The ${SIDE[direction].toLowerCase()} pitch wasn't made`, { description: e instanceof ApiError ? e.message : undefined }),
      },
    );
  };

  return (
    <main>
      <PageHeader
        photo="pitch-clearing"
        crumb={
          <>
            <Link href="/pitches" className="underline underline-offset-2">
              Pitches
            </Link>
            {pitch && <Provenance kind={pitch.prompt_version ? "illustrative" : "real"} detail={pitch.prompt_version ? "words written by a model over sourced figures" : "figures from the report, no narrative"} />}
          </>
        }
        title={
          missing ? (
            "No such pitch"
          ) : pitch ? (
            <>
              {SIDE[pitch.direction]} <span className="num">{pitch.ticker}</span>
            </>
          ) : (
            "Pitch"
          )
        }
        lead={pitch ? `${c ? `${shownName(c)}. ` : ""}Every figure on a slide is from the research report, and the size is from the fund's mandate.` : undefined}
        actions={
          pitch &&
          report && (
            <>
              <ToggleGroup label="Side of the pitch" value={pitch.direction} onChange={switchSide} options={SIDES} />
              <Button onClick={() => void stage.current?.requestFullscreen?.()}>Present</Button>
              {isMockMode() ? (
                <Button disabled title="The PowerPoint file is written by the engine, which mock mode doesn't run.">
                  Download PowerPoint
                </Button>
              ) : (
                <a href={`${apiBaseUrl()}/api/pitches/${encodeURIComponent(pitch.id)}/deck.pptx`} download className="inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand hover:bg-brand/90">
                  Download PowerPoint
                </a>
              )}
            </>
          )
        }
      />
      <div className="mx-auto w-full max-w-360 px-4 pb-16 sm:px-6">
        {missing ? (
          <p className="text-label text-ink-soft">
            There is no pitch with this id.{" "}
            <Link href="/pitches" className="text-brand underline underline-offset-2">
              See every pitch
            </Link>
            .
          </p>
        ) : q.error || reportQ.error ? (
          <ErrorState source={q.error ? "The pitch" : "The pitch's research report"} onRetry={() => void (q.error ? q.refetch() : reportQ.refetch())} />
        ) : !pitch || !reportQ.data ? (
          <div role="status" aria-label="Loading the pitch" className="space-y-3">
            <Skeleton shape="block" className="h-96" />
          </div>
        ) : !report || !current ? (
          <ErrorState source="The pitch's research report" detail="The report this pitch was made from isn't stored any more, so its figures can't be shown." />
        ) : (
          <div className="space-y-4">
            {!pitch.prompt_version && (
              <p role="note" className="max-w-200 rounded-panel border border-line bg-paper p-4 text-label text-ink-soft">
                <span className="font-semibold text-ink">No narrative.</span> This pitch was made without a model. Each slide shows the report&apos;s figures for that part of the case; the argument in words isn&apos;t written yet.
              </p>
            )}
            {make.isPending && (
              <p role="status" className="text-label text-ink-soft">
                Making the other side of this pitch.
              </p>
            )}
            <div className="grid gap-6 lg:grid-cols-[11rem_minmax(0,1fr)] xl:grid-cols-[11rem_minmax(0,1fr)_19rem]">
              <nav aria-label="Slides" className="min-w-0">
                <ol className="flex gap-2 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible lg:pb-0">
                  {slides.map((s, i) => (
                    <li key={s.section.key} className="shrink-0">
                      <button
                        type="button"
                        aria-current={i === at ? "true" : undefined}
                        onClick={() => setAt(i)}
                        className="block w-36 rounded-control border border-line bg-paper px-3 py-2 text-left transition-colors duration-150 ease-out hover:border-line-strong aria-[current]:border-brand aria-[current]:bg-dune lg:w-full"
                      >
                        <span className="block text-meta text-muted">{formatCount(i + 1)}</span>
                        <span className="block text-label font-medium text-ink">{s.section.title}</span>
                        <span className="block text-meta text-muted">{slideCount(s)}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              </nav>
              <div ref={stage} role="region" aria-label="Slide" className="dotted-canvas flex min-w-0 items-center justify-center rounded-panel p-4 sm:p-8">
                <SlideCard s={current} pitch={pitch} nth={at + 1} of={slides.length} names={names} />
              </div>
              <div className="lg:col-start-2 xl:col-start-3">
                <Inspector s={current} pitch={pitch} report={report} names={names} />
              </div>
            </div>
            <p className="text-meta text-muted">Left and right arrow keys move between slides.</p>
          </div>
        )}
      </div>
    </main>
  );
}
