"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useSkyOpen } from "@/components/sky/useSkyActs";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Provenance } from "@/components/ui/Provenance";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { notify } from "@/components/ui/Toast";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { apiBaseUrl, isMockMode } from "@/lib/api/config";
import { useCompany, useMakePitch, useMeta, useMetrics, usePitch, usePitches, useReport } from "@/lib/api/hooks";
import { formatCount, formatDateTimeEt, formatFrac } from "@/lib/format";
import { shownName } from "@/lib/names";
import { type CompRow, deck, type Direction, otherSide, type Pitch, SIDE, sizingLines, type Slide, slideCount } from "@/lib/pitch";
import { type Claim, claimLabel, claimSource, claimValue, isAssumption, type Report } from "@/lib/research";
import { wordsNote } from "./words";

type Names = ReadonlyMap<string, { name: string }>;
const SIDES = [
  { value: "long", label: "Long" },
  { value: "short", label: "Short" },
] as const;
// A peer figure the report has no claim for (missing, or not meaningful: the report says which).
const NO_FIGURE = "no figure";
// A synthetic build is labelled on every slide, as in the PowerPoint file (principle 13).
const SYNTHETIC = "Synthetic data: not a real company";

// A card over the sky (DUNE.md §3: 86% of the card colour). Every figure outside a slide sits on
// one, so the page's body can be open to the sky (useSkyOpen).
const CARD = "rounded-panel bg-paper-sky shadow-card ring-1 ring-line";

const flagName = (c: Claim) => (c.key.split(".")[1] ?? "").replaceAll("_", " ");
const fiscalYear = (c: Claim) => `FY${(c.period_end ?? "").slice(0, 4)}`;
const cap = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);

/** Figures as tiles: the value in the serif, its label under it, a hairline above. */
function Tiles({ claims, names, label }: { claims: Claim[]; names: Names; label: string }) {
  return (
    <ul aria-label={label} className="grid grid-cols-2 content-start gap-x-6 gap-y-4">
      {claims.map((c) => (
        <li key={c.id} className="min-w-0 border-t border-line pt-2">
          <p className="num font-display text-title text-ink">{claimValue(c)}</p>
          <p className="text-meta text-muted">{claimLabel(c, names)}</p>
        </li>
      ))}
    </ul>
  );
}

/** Revenue by fiscal year: a bar per year, labelled with the report's own figure. The latest year is gold. */
function Bars({ points }: { points: Claim[] }) {
  const peak = Math.max(...points.map((c) => Math.abs(c.value ?? 0)), 0) || 1;
  return (
    <figure className="flex min-h-40 flex-col">
      <figcaption className="text-meta font-semibold text-ink">Revenue by fiscal year</figcaption>
      <ol aria-label="Revenue by fiscal year" className="mt-2 flex flex-1 items-stretch gap-2 border-b border-ink">
        {points.map((c, i) => (
          <li key={c.id} className="flex min-w-0 flex-1 flex-col items-center">
            <span className="num text-meta font-semibold text-ink">{claimValue(c)}</span>
            <div className="relative mt-1 min-h-16 w-3/5 flex-1">
              <svg viewBox="0 0 10 100" preserveAspectRatio="none" aria-hidden className="absolute inset-0 h-full w-full">
                <rect x="0" y={100 - (Math.abs(c.value ?? 0) / peak) * 100} width="10" height={(Math.abs(c.value ?? 0) / peak) * 100} className={i === points.length - 1 ? "fill-brand-soft" : "fill-brand"} />
              </svg>
            </div>
          </li>
        ))}
      </ol>
      <ol aria-hidden className="mt-1 flex gap-2">
        {points.map((c) => (
          <li key={c.id} className="num min-w-0 flex-1 text-center text-meta text-muted">
            {fiscalYear(c)}
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** The company against its peers: the one table a pitch has, as an analyst's comps table. */
function Comps({ rows, ticker, names }: { rows: CompRow[]; ticker: string; names: Names }) {
  return (
    <table className="w-full border-collapse text-label">
      <caption className="sr-only">{ticker} against its peers</caption>
      <thead>
        <tr className="bg-brand text-meta text-on-brand">
          <th scope="col" className="px-3 py-2 text-left font-semibold">
            Measure
          </th>
          <th scope="col" className="num px-3 py-2 text-right font-semibold">
            {ticker}
          </th>
          <th scope="col" className="px-3 py-2 text-right font-semibold">
            Peer median
          </th>
          <th scope="col" className="px-3 py-2 text-right font-semibold">
            Percentile among peers
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.metric} className="border-b border-line even:bg-dune">
            <th scope="row" className="px-3 py-2 text-left font-normal text-ink">
              {names.get(r.metric)?.name ?? r.metric.replaceAll("_", " ")}
            </th>
            <td className="num px-3 py-2 text-right font-semibold text-ink">{claimValue(r.company)}</td>
            <td className="num px-3 py-2 text-right text-ink">{r.median ? claimValue(r.median) : NO_FIGURE}</td>
            <td className="num px-3 py-2 text-right text-ink">{r.percentile ? claimValue(r.percentile) : NO_FIGURE}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A panel of label and value rows: the DCF's assumptions (labelled as choices) and inputs. */
function Panel({ title, claims, names }: { title: string; claims: Claim[]; names: Names }) {
  return (
    <div className="rounded-control bg-dune p-4">
      <p className="text-meta font-semibold text-ink">{title}</p>
      <ul aria-label={title} className="mt-2 divide-y divide-line border-t border-line">
        {claims.map((c) => (
          <li key={c.id} className="flex items-baseline justify-between gap-3 py-1.5 text-meta">
            <span className="text-ink-soft">
              {cap(claimLabel(c, names).replace(/^DCF (assumption|input|result): /, ""))}
              {isAssumption(c) && " (a choice)"}
            </span>
            <span className="num text-label font-semibold text-ink">{claimValue(c)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The recommendation up front, as on the deck's cover: the call, the company, the price and the size. */
function Cover({ s, pitch, company, synthetic }: { s: Slide; pitch: Pitch; company: string | null; synthetic: boolean }) {
  const id = useId();
  const names: Record<string, string> = { "metric.price": "Price", "metric.market_cap": "Market cap", "metric.pe_ttm": "P/E (TTM)" };
  const size = pitch.sizing;
  return (
    <article data-theme="night" aria-labelledby={id} aria-roledescription="slide" data-slide="cover" className="@container flex w-full max-w-240 flex-col rounded-control bg-paper p-6 text-ink shadow-lift sm:aspect-video sm:p-10">
      <p className="flex items-baseline justify-between gap-4">
        <span className="font-display text-title font-semibold text-ink">Glint</span>
        {synthetic && <span className="text-meta font-semibold text-brand">{SYNTHETIC}</span>}
      </p>
      <p className="mt-auto pt-6 text-label font-semibold text-brand">Stock pitch</p>
      <h2 id={id} className="font-display text-headline text-ink sm:text-display">
        {SIDE[pitch.direction]} <span className="num">{pitch.ticker}</span>
      </h2>
      <div aria-hidden className="mt-3 h-0.5 w-16 bg-brand" />
      {company && <p className="mt-3 text-title text-ink-soft">{company}</p>}
      <ul aria-label="The call in figures" className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
        {s.tiles.map((c) => (
          <li key={c.id} className="border-t border-line-strong pt-2">
            <p className="num font-display text-title text-ink">{claimValue(c)}</p>
            <p className="text-meta text-muted">{names[c.key] ?? c.key}</p>
          </li>
        ))}
        {size && (
          <li className="border-t border-line-strong pt-2">
            <p className="num font-display text-title text-ink">{size.fund_can_act ? formatFrac(size.max_size) : "No shorts"}</p>
            <p className="text-meta text-muted">{size.fund_can_act ? "Largest size the mandate allows" : "The fund can't act: its mandate allows none"}</p>
          </li>
        )}
      </ul>
    </article>
  );
}

/**
 * One slide, 16:9 from the tablet up, on Dune's paper (DUNE.md §3: sand ground, dark ink, bronze
 * and copper, whatever the page's theme is), laid out and coloured as the PowerPoint deck is
 * (engine/glint/pitch/deck.py): the kicker and the synthetic label in bronze, a copper mark under
 * the title and beside each flag, copper for the latest bar. It holds the report's figures and
 * nothing a model wrote unless the pitch has prose.
 */
function SlideCard({ s, pitch, company, nth, names, synthetic }: { s: Slide; pitch: Pitch; company: string | null; nth: number; names: Names; synthetic: boolean }) {
  const id = useId();
  if (s.key === "cover") return <Cover s={s} pitch={pitch} company={company} synthetic={synthetic} />;
  const size = pitch.sizing;
  const lines = sizingLines(pitch);
  return (
    <article data-theme="paper" aria-labelledby={id} aria-roledescription="slide" data-slide={s.key} className="@container flex w-full max-w-240 flex-col rounded-control bg-paper p-6 text-ink shadow-lift sm:aspect-video sm:p-8">
      <p data-kicker className="flex justify-between gap-4 text-meta font-semibold text-brand">
        <span>
          {SIDE[pitch.direction]} <span className="num">{pitch.ticker}</span>
          {company && `, ${company}`}
        </span>
        {synthetic && <span>{SYNTHETIC}</span>}
      </p>
      <h2 id={id} className="mt-1 font-display text-title text-ink">
        {s.title}
        {s.subtitle && `: ${s.subtitle.toLowerCase()}`}
      </h2>
      <div aria-hidden className="mt-2 border-t border-ink">
        <div data-title-mark className="-mt-px h-0.5 w-12 bg-brand-soft" />
      </div>
      {/* The slide's words read in the body face; the display face is for its title and figures (DUNE.md §4). */}
      {s.section?.text?.split(/\n{2,}/).map((para, i) => (
        <p key={i} data-slide-words className="mt-3 max-w-160 text-prose text-ink-soft">
          {para}
        </p>
      ))}
      <div className="mt-4 grid flex-1 content-start gap-6 sm:grid-cols-2">
        {s.key === "sizing" ? (
          <div className="sm:col-span-2">
            {size?.fund_can_act ? (
              <>
                <p className="num font-display text-display text-ink">{formatFrac(size.max_size)}</p>
                <p className="font-display text-figure text-ink">of the fund is the largest size every limit allows.</p>
              </>
            ) : (
              <p className="max-w-160 font-display text-title text-ink">{lines[0]}</p>
            )}
            <div className="mt-4 space-y-1 rounded-control bg-dune p-4 text-meta text-ink-soft">
              {lines.slice(1).map((line) => (
                <p key={line} className="text-ink">
                  {line}
                </p>
              ))}
              <p>The size is worked out by the limit checker from the mandate and the fund&apos;s holdings at its last session. No model sets it, and a pitch decides nothing: only the fund&apos;s agents do, inside the mandate.</p>
            </div>
          </div>
        ) : s.comps.length > 0 ? (
          <div className="sm:col-span-2">
            <Comps rows={s.comps} ticker={pitch.ticker} names={names} />
          </div>
        ) : (
          <>
            {s.key === "risks" && (
              <ul aria-label="Flags" className="content-start space-y-3">
                {s.rows.length === 0 && <li className="font-display text-figure text-ink">This build raises no flags.</li>}
                {s.rows.map((c) => (
                  <li key={c.id} className="border-l-2 border-brand-soft pl-3">
                    <p className="font-display text-figure text-ink">{cap(flagName(c))}</p>
                    <p className="text-meta text-muted">
                      {cap(claimLabel(c, names).replace(/^Flag evidence \([^)]*\): /, ""))} <span className="num font-semibold text-ink">{claimValue(c)}</span>
                    </p>
                  </li>
                ))}
              </ul>
            )}
            {s.tiles.length > 0 && <Tiles claims={s.tiles} names={names} label={`${s.title}: figures`} />}
            {s.bars.length > 0 && <Bars points={s.bars} />}
            {s.key === "valuation" && s.rows.length > 0 && <Panel title="Discounted cash flow" claims={s.rows} names={names} />}
          </>
        )}
      </div>
      <div className="mt-4 flex items-baseline gap-4 border-t border-line pt-2 text-meta text-muted">
        <span className="font-display text-label font-semibold text-ink">Glint</span>
        <span className="min-w-0 flex-1" />
        <span className="num font-semibold text-ink">{formatCount(nth)}</span>
      </div>
    </article>
  );
}

/** Where every number on the slide comes from, then the size and what this pitch was made from. */
function Inspector({ s, pitch, report, names }: { s: Slide; pitch: Pitch; report: Report; names: Names }) {
  const reportHref = `/research/${encodeURIComponent(pitch.ticker)}`;
  return (
    <aside aria-label="Sources and sizing" className="space-y-4 text-label">
      <Reveal as="section" aria-labelledby="pitch-sources-h" className={`${CARD} p-4`}>
        <h2 id="pitch-sources-h" className="text-label font-semibold text-ink">
          Numbers on this slide
        </h2>
        {s.key === "sizing" ? (
          <p className="mt-2 text-ink-soft">The size on this slide is worked out by the limit checker from the fund&apos;s mandate and its holdings at the last session. No model sets it.</p>
        ) : s.shown.length === 0 ? (
          <p className="mt-2 text-ink-soft">This slide shows no figures.</p>
        ) : (
          <ul aria-label="Numbers on this slide, each with its source" className="mt-2 divide-y divide-line border-t border-line">
            {s.shown.map((c) => (
              <li key={c.id} className="py-2">
                <p className="flex justify-between gap-3">
                  <span className="text-ink-soft">{claimLabel(c, names)}</span>
                  <span className="num font-semibold text-ink">{claimValue(c)}</span>
                </p>
                <p className="mt-0.5 text-meta text-muted">
                  {claimSource(c, names)}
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
      </Reveal>
      <Reveal as="section" aria-labelledby="pitch-sizing-h" className={`${CARD} p-4`}>
        <h2 id="pitch-sizing-h" className="text-label font-semibold text-ink">
          Sizing
        </h2>
        <p className="mt-1 text-meta text-muted">Set by your mandate, not by a model.</p>
        <div className="mt-2 space-y-1.5 text-ink-soft">
          {sizingLines(pitch).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      </Reveal>
      <Reveal as="section" aria-labelledby="pitch-about-h" className={`${CARD} space-y-1.5 p-4 text-meta text-muted`}>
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
      </Reveal>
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
  const synthetic = useMeta().data?.synthetic === true;
  const names = useMemo<Names>(() => new Map((metrics.data?.metrics ?? []).map((m) => [m.id, m])), [metrics.data]);
  const { slides, unwritten } = useMemo(() => (pitch && report ? deck(pitch, report) : { slides: [], unwritten: [] }), [pitch, report]);
  const [at, setAt] = useState(0);
  const current = slides[Math.min(at, Math.max(slides.length - 1, 0))];
  const stage = useRef<HTMLDivElement>(null);
  const missing = q.error instanceof ApiError && q.error.status === 404;
  const c = company.data?.company;
  useSkyOpen(); // slides are paper, the panel is on cards, the strip's numbers on the ground's colour
  // The canvas with the slide is the page's primary card: the one box the sky points at, once it is drawn. No rail outside Home.
  useSkyFocus(stage, { rail: false, disabled: !(pitch && report && current) || Boolean(q.error || reportQ.error) });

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
        photo="pitch"
        crumb={
          <>
            {pitch && (
              <Link href={`/research/${encodeURIComponent(pitch.ticker)}`} className="inline-flex items-center gap-1 underline underline-offset-2">
                <Icon name="chevron-right" className="rotate-180" />
                Research report
              </Link>
            )}
            <Link href="/pitches" className="underline underline-offset-2">
              Pitches
            </Link>
            {pitch && <Provenance kind={pitch.prompt_version ? "illustrative" : "real"} detail={pitch.prompt_version ? "words written by a model over sourced figures" : "figures from the report, no narrative"} />}
          </>
        }
        // "Adobe, long": the company by name, then the side. The ticker stands in until the name loads.
        title={missing ? "No such pitch" : pitch ? `${c ? shownName(c) : pitch.ticker}, ${SIDE[pitch.direction].toLowerCase()}` : "Pitch"}
        lead={
          pitch ? (
            <>
              <b className="num font-semibold">{pitch.ticker}</b> Every figure on a slide is from the research report, and the size is from the fund&apos;s mandate.
            </>
          ) : undefined
        }
        actions={
          pitch &&
          report && (
            <>
              <ToggleGroup label="Side of the pitch" value={pitch.direction} onChange={switchSide} options={SIDES} />
              <Button onClick={() => void stage.current?.requestFullscreen?.()}>Present</Button>
              <Button onClick={() => window.print()}>Print</Button>
              {isMockMode() ? (
                <Button disabled title="The PowerPoint file is written by the engine, which mock mode doesn't run.">
                  Export PowerPoint
                </Button>
              ) : (
                <a href={`${apiBaseUrl()}/api/pitches/${encodeURIComponent(pitch.id)}/deck.pptx`} download className="inline-flex h-ctl items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand hover:bg-brand-soft">
                  Export PowerPoint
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
              <p role="note" className={`max-w-200 p-4 text-label text-ink-soft ${CARD}`}>
                <span className="font-semibold text-ink">No narrative.</span> This pitch was made without a model. Each slide shows the report&apos;s figures for that part of the case; the argument in words isn&apos;t written yet.
                {unwritten.length > 0 && ` Not written yet, so without a slide: ${unwritten.map((u) => u.title).join(", ")}.`}
              </p>
            )}
            {pitch.prompt_version && (
              <p role="note" className={`max-w-200 p-4 text-label text-ink-soft ${CARD}`}>
                <span className="font-semibold text-ink">Words by a model.</span> {wordsNote(pitch)}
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
                    <li key={s.key} className="flex shrink-0 items-start gap-2">
                      {/* The slide's number sits on the ground's own colour, so no figure is straight on the sky. */}
                      <span aria-hidden className="num mt-1 w-4 rounded-control bg-ground text-center text-meta text-muted">
                        {formatCount(i + 1)}
                      </span>
                      <button
                        type="button"
                        data-theme={s.key === "cover" ? "night" : "paper"}
                        aria-current={i === at ? "true" : undefined}
                        aria-label={`Slide ${formatCount(i + 1)}: ${s.title}, ${slideCount(s).toLowerCase()}`}
                        onClick={() => setAt(i)}
                        className={`flex aspect-video w-36 flex-col rounded-control p-2 text-left ring-1 ring-line transition-shadow duration-150 ease-out hover:ring-line-strong aria-[current]:ring-2 aria-[current]:ring-hand lg:w-full bg-paper`}
                      >
                        <span className="font-display text-meta font-medium text-ink">{s.title}</span>
                        <span className="mt-auto text-meta text-muted">{slideCount(s)}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              </nav>
              {/* self-start: the canvas is as tall as the slide, not as the panel beside it. Presenting, it fills the screen and centres. */}
              <div ref={stage} role="region" aria-label="Slide" className="dotted-canvas flex min-w-0 flex-col items-center justify-center gap-3 self-start rounded-panel p-4 sm:p-8">
                <p data-slide-place className="num w-full max-w-240 text-meta text-muted">
                  Slide {formatCount(at + 1)} of {formatCount(slides.length)}, {current.title}
                </p>
                <SlideCard s={current} pitch={pitch} company={c ? shownName(c) : null} nth={at + 1} names={names} synthetic={synthetic} />
              </div>
              <div className="lg:col-start-2 xl:col-start-3">
                <Inspector s={current} pitch={pitch} report={report} names={names} />
              </div>
            </div>
            <p className="text-meta text-muted">Left and right arrow keys move between slides. Print gives every slide, one to a page.</p>
            {/* The print layout: the whole deck, one slide per page. Not rendered on screen (globals.css). */}
            <div className="pitch-print" aria-hidden>
              {slides.map((s, i) => (
                <SlideCard key={s.key} s={s} pitch={pitch} company={c ? shownName(c) : null} nth={i + 1} names={names} synthetic={synthetic} />
              ))}
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
