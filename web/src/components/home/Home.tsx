"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import { NullValue } from "@/components/ui/NullValue";
import { PreviewFrame } from "@/components/ui/PreviewFrame";
import { Provenance } from "@/components/ui/Provenance";
import { Surface } from "@/components/ui/Surface";
import { Figure } from "@/components/ui/Figure";
import { Slider } from "@/components/ui/Slider";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { DateText } from "@/components/ui/Type";
import { useMeta, useMetrics } from "@/lib/api/hooks";
import { callsEnabled } from "@/lib/features";
import type { ForestPhoto } from "@/lib/forest";
import { formatCount, formatDate, formatDateEt, formatFrac, formatUsd } from "@/lib/format";

// Home (docs/design/HANDOFF.md §5, WT-42): the whole forest, top to bottom. Product panels here
// are samples about a fictional company, each labelled Illustrative (principle 13); the only
// real figures are the four in "Every number has roots", read from the build. Nothing on this
// page calls a model, and only the hero's debate moves (motion rule 3).

const PRIMARY = "inline-flex h-11 items-center rounded-control bg-brand px-5 text-prose font-medium text-on-brand transition-colors duration-150 ease-out hover:bg-brand/90";
const SECONDARY = "inline-flex h-11 items-center rounded-control border border-line-strong bg-paper/70 px-5 text-prose text-ink transition-colors duration-150 ease-out hover:border-ink-soft";
// The call reader's section and the copy that names calls show only while its flag is on (WT-61).
const CALLS = callsEnabled();
const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";
const H2 = "font-display text-headline font-medium text-ink";

const DEBATE: { who: string; tone: string; line: string }[] = [
  { who: "Analyst", tone: "bg-agent-analyst", line: "Proposes 4.0% in QLMR: margins widening for three years, free cash flow covers the buyback." },
  { who: "Mandate check", tone: "bg-ink-soft", line: "2.5% is the most that passes: Industrials would go over the sector limit." },
  { who: "Risk manager", tone: "bg-agent-risk", line: "Accepts 2.5%. Asks what happens if the largest customer, 18% of revenue, leaves." },
  { who: "Portfolio manager", tone: "bg-agent-pm", line: "Approves 2.5%, to review after the next 10-Q." },
  { who: "You", tone: "bg-brand", line: "Approve, resize or reject. Nothing is ordered until you decide." },
];

/** True once the element has been on screen: a sample plays once when you reach it, then holds. */
function useSeen(): [(el: Element | null) => void, boolean] {
  const [node, setNode] = useState<Element | null>(null);
  // Without the observer (very old browsers) a sample simply shows its final state.
  const [seen, setSeen] = useState(() => typeof window !== "undefined" && typeof IntersectionObserver !== "function");
  useEffect(() => {
    if (!node || seen) return;
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && setSeen(true), { threshold: 0.35 });
    io.observe(node);
    return () => io.disconnect();
  }, [node, seen]);
  return [setNode, seen];
}

/** A part of a sample that arrives in turn once the sample is seen (stilled by the reduced-motion rule). */
const arrive = (seen: boolean, i: number) => ({
  className: `transition-[opacity,translate] duration-500 ease-out ${seen ? "opacity-100" : "translate-y-2 opacity-0"}`,
  style: { transitionDelay: seen ? `${i * 140}ms` : "0ms" },
});

// Sixty fictional companies for the Screen sample, from a fixed seed so every visit shows the
// same sample. The counts in the panel are real counts over this list, nothing more.
const SAMPLE = (() => {
  let x = 7;
  const next = () => (x = (x * 16807) % 2147483647) / 2147483647;
  return Array.from({ length: 60 }, () => ({ roic: -0.05 + next() * 0.45, debt: -1 + next() * 6 }));
})();

function ScreenSample() {
  const [ref, seen] = useSeen();
  const [min, setMin] = useState(15);
  const passRoic = useMemo(() => SAMPLE.filter((c) => c.roic >= min / 100), [min]);
  const passBoth = passRoic.filter((c) => c.debt < 2);
  // Before the sample is seen no filter is applied, so the counts fall as you arrive.
  const trays: [string, number, string][] = [
    ["Sample universe", SAMPLE.length, "fictional companies"],
    [`ROIC at least ${formatFrac(min / 100)}`, seen ? passRoic.length : SAMPLE.length, `removes ${formatCount(SAMPLE.length - passRoic.length)}`],
    ["Net debt under 2x EBITDA", seen ? passBoth.length : SAMPLE.length, `removes ${formatCount(passRoic.length - passBoth.length)}`],
  ];
  return (
    <div ref={ref}>
      <Sample detail="a sample screen over 60 fictional companies; drag the filter">
        <ol className="grid gap-2 sm:grid-cols-3">
          {trays.map(([label, n, sub]) => (
            <li key={label.slice(0, 8)} className="rounded-control bg-well p-3">
              <p className="text-meta text-ink-soft">{label}</p>
              <Figure value={n} format={formatCount} size="md" />
              <p className="text-meta text-muted">{sub}</p>
            </li>
          ))}
        </ol>
        <div className="mt-4">
          <Slider label="ROIC at least" value={min} min={5} max={30} step={1} onChange={setMin} valueText={formatFrac(min / 100)} />
        </div>
      </Sample>
    </div>
  );
}

// Where the marked words fall along a fictional call (0..1), per word list.
const CALL_MARKS = { hedging: [0.12, 0.47, 0.52, 0.55, 0.71, 0.9], positive: [0.05, 0.09, 0.14, 0.2, 0.31, 0.38, 0.66, 0.83] } as const;
type CallFeature = keyof typeof CALL_MARKS;

function CallSample() {
  const [feature, setFeature] = useState<CallFeature>("hedging");
  const marks = CALL_MARKS[feature];
  return (
    <Sample detail="a sample call; choose the words to mark">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <ToggleGroup
          label="Words to mark"
          value={feature}
          onChange={setFeature}
          options={[
            { value: "hedging", label: "Hedging" },
            { value: "positive", label: "Positive" },
          ]}
        />
        <p className="text-label text-ink-soft" role="status">
          <span className="num text-ink">{formatCount(marks.length)}</span> {feature} words from management
        </p>
      </div>
      <div aria-hidden className="relative mt-4 h-24 overflow-hidden rounded-control bg-well">
        {/* Eight wisps, reused across lists so they drift to their new places instead of popping. */}
        {Array.from({ length: 8 }, (_, i) => {
          const at = marks[i];
          return (
            <span key={i} style={{ left: `${(at ?? marks[marks.length - 1]!) * 100}%` }} className={`absolute bottom-0 transition-[left,opacity] duration-700 ease-out ${at === undefined ? "opacity-0" : "opacity-100"}`}>
              <span className="absolute bottom-1 -left-9 h-14 w-18 rounded-full bg-ink/30 blur-md" />
              <span className="absolute bottom-0 -left-px h-2 w-0.5 rounded-full bg-brand" />
            </span>
          );
        })}
        <span className="absolute inset-y-0 left-[42%] w-px bg-line-strong" />
      </div>
      <p className="mt-2 flex justify-between text-meta text-muted">
        <span>Prepared remarks</span>
        <span>Questions and answers</span>
      </p>
    </Sample>
  );
}

function ResearchSample() {
  const [ref, seen] = useSeen();
  const rows: [string, string, string][] = [
    ["Operating margin", "18.4%", "Glint metric, trailing twelve months"],
    ["Revenue, fiscal year", "$2.31B", "Filing line item, 10-K"],
    ["Largest customer", "18% of revenue", "Filing text, customers at 10% or more"],
  ];
  return (
    <div ref={ref}>
      <Sample detail="a sample report about a fictional company">
        <p className="font-display text-title text-ink">QLMR Quillmere Instruments</p>
        <ul className="mt-2 divide-y divide-line border-y border-line">
          {rows.map(([a, b, sub], i) => (
            <li key={a} {...arrive(seen, i)}>
              <ul>
                <Row a={a} b={b} sub={sub} />
              </ul>
            </li>
          ))}
        </ul>
      </Sample>
    </div>
  );
}

function PitchSample() {
  const [ref, seen] = useSeen();
  return (
    <div ref={ref}>
      <Sample detail="a sample slide">
        <div className="dotted-canvas rounded-control p-4">
          <div className="rounded-control bg-paper p-4 ring-1 ring-line">
            <p {...arrive(seen, 0)} className={`text-meta text-muted ${arrive(seen, 0).className}`}>
              Long, 2.5% of the fund
            </p>
            <p {...arrive(seen, 1)} className={`mt-1 font-display text-title text-ink ${arrive(seen, 1).className}`}>
              Margins are widening and the buyback is paid from cash
            </p>
            <p {...arrive(seen, 2)} className={`mt-2 text-meta text-ink-soft ${arrive(seen, 2).className}`}>
              3 figures on this slide, each with its source
            </p>
          </div>
        </div>
      </Sample>
    </div>
  );
}

function DebateSample() {
  const [ref, seen] = useSeen();
  const limits: [string, string, number][] = [
    ["Single name", "2.5% of a 15.0% limit", 2.5 / 15],
    ["Sector: Industrials", "34.1% of a 35.0% limit", 34.1 / 35],
    ["Cash after the trade", "9.2%, floor 5.0%", 0.092],
  ];
  return (
    <div ref={ref}>
      <Sample detail="a sample mandate check">
        <ul className="space-y-3 text-label">
          {limits.map(([label, text, used], i) => (
            <li key={label}>
              <p className="flex justify-between gap-3">
                <span className="text-ink">{label}</span>
                <span className="num text-ink-soft">{text}</span>
              </p>
              <div aria-hidden className="mt-1 h-2 overflow-hidden rounded-full bg-well ring-1 ring-line ring-inset">
                <div className="h-full rounded-full bg-ink-soft transition-[width] duration-700 ease-out" style={{ width: seen ? `${used * 100}%` : "0%", transitionDelay: `${i * 160}ms` }} />
              </div>
            </li>
          ))}
        </ul>
      </Sample>
    </div>
  );
}

function FundSample() {
  const [ref, seen] = useSeen();
  return (
    <div ref={ref}>
      <Sample detail="a sample fund">
        <ul className="grid gap-4 sm:grid-cols-3">
          <li>
            <p className="text-meta text-muted">Fund value</p>
            {/* Starts at the sample's opening capital and counts to its value when you reach it. */}
            <Figure value={seen ? 1_040_000 : 1_000_000} format={formatUsd} size="md" />
          </li>
          {[
            ["Against SPY", "1.8 pp ahead"],
            ["Drawdown", "−3.1%"],
          ].map(([label, v], i) => (
            <li key={label} {...arrive(seen, i + 1)}>
              <p className="text-meta text-muted">{label}</p>
              <p className="num text-figure font-semibold text-ink">{v}</p>
            </li>
          ))}
        </ul>
      </Sample>
    </div>
  );
}


function Sample({ children, detail }: { children: ReactNode; detail: string }) {
  return (
    <Surface kind="lift" className="p-5">
      <Provenance kind="illustrative" detail={detail} />
      <div className="mt-3">{children}</div>
    </Surface>
  );
}

function Step({ n, title, body, href, cta, photo, children }: { n: number; title: string; body: string; href: string; cta: string; photo: ForestPhoto; children: ReactNode }) {
  return (
    <li className="grid items-center gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <div>
        <p className="num text-label text-muted">Step {n} of 5</p>
        <h3 className="mt-1 font-display text-headline font-medium text-ink">{title}</h3>
        <p className="mt-3 max-w-120 text-prose text-ink-soft">{body}</p>
        <p className="mt-4">
          <Link href={href} className="text-prose text-brand underline underline-offset-4">
            {cta}
          </Link>
        </p>
      </div>
      <Backdrop photo={photo} shade="tile" shared sizes="(min-width: 64rem) 60vw, 100vw" className="rounded-tile px-5 py-8 ring-1 ring-line sm:px-9 sm:py-11">
        {children}
      </Backdrop>
    </li>
  );
}

const Row = ({ a, b, sub }: { a: string; b: string; sub?: string }) => (
  <li className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-2 text-label">
    <span className="text-ink-soft">{a}</span>
    <span className="num font-semibold text-ink">{b}</span>
    {sub && <span className="col-span-2 text-meta text-muted">{sub}</span>}
  </li>
);

function Roots() {
  const meta = useMeta();
  const metrics = useMetrics();
  const m = meta.data;
  const figures: { label: string; value: ReactNode; note: string }[] = [
    { label: "Companies in this build", value: m ? formatCount(m.universe_counts?.companies ?? 0) : null, note: "Each one screened from its own filings." },
    { label: "Metrics, each with its formula", value: metrics.data ? formatCount(metrics.data.metrics.length) : null, note: "Inputs, period and unit are shown wherever a metric is." },
    { label: "Filings read up to", value: m ? <DateText iso={m.as_of.fundamentals}>{formatDateEt(m.as_of.fundamentals)}</DateText> : null, note: "SEC XBRL filings are the first tier." },
    { label: "Prices at the close of", value: m ? <DateText iso={m.as_of.prices}>{formatDate(m.as_of.prices)}</DateText> : null, note: "Market prices are a labelled second tier." },
  ];
  return (
    <ul aria-label="From this build" className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
      {figures.map((f) => (
        <li key={f.label}>
          <p className="num text-figure-xl font-semibold text-ink">{f.value ?? (meta.error || metrics.error ? <NullValue note={null} fallbackReason="The build's details didn't load." /> : "…")}</p>
          <p className="mt-1 text-label text-ink">{f.label}</p>
          <p className="mt-1 text-meta text-ink-soft">{f.note}</p>
        </li>
      ))}
    </ul>
  );
}

export function Home() {
  return (
    <main>
      {/* 1. Hero */}
      <Backdrop photo="home-hero" shade="header" priority drift className="-mt-shell">
        <div aria-hidden className="h-shell bg-linear-to-b/oklab from-ground/80 to-transparent" />
        <div className={`${WRAP} grid items-center gap-10 pt-14 pb-20 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)] lg:pt-24 lg:pb-28`}>
          <div>
            <h1 className="font-display text-headline font-medium text-ink sm:text-display lg:text-hero">Your personal agentic hedge fund</h1>
            <p className="mt-5 max-w-130 text-prose text-ink">
              Glint screens every US-listed company from its own filings, writes research you can check line by line, and runs a fund where agents argue each trade inside a
              mandate you set. You make the final call.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <Link href="/fund" className={PRIMARY}>
                Open your fund
              </Link>
              <Link href="/screener" className={SECONDARY}>
                Run a screen
              </Link>
            </div>
            <p className="mt-5 text-label text-ink-soft">Runs on paper money today. Real capital is on the roadmap.</p>
          </div>
          <Surface kind="lift" className="p-5 sm:p-6">
            <PreviewFrame kind="illustrative" detail="a sample debate about a fictional company" steps={DEBATE.length} stepMs={2200}>
              {(step) => (
                <ol className="space-y-2">
                  {DEBATE.map((d, i) => (
                    <li key={d.who} className={`rounded-control bg-well px-3 py-2.5 transition-colors duration-200 ${i <= step ? "text-ink" : "text-muted"}`}>
                      <p className="flex items-center gap-2 text-meta font-semibold">
                        <span aria-hidden className={`size-2 rounded-full ${d.tone}`} />
                        {d.who}
                      </p>
                      <p className="mt-0.5 text-label">{d.line}</p>
                    </li>
                  ))}
                </ol>
              )}
            </PreviewFrame>
          </Surface>
        </div>
      </Backdrop>

      {/* 2. Built on */}
      <section aria-label="Built on" className={`${WRAP} py-10`}>
        <p className="text-label text-muted">Built on public filings and open tools</p>
        <ul className="mt-3 flex flex-wrap gap-x-8 gap-y-2 font-display text-title text-ink-soft">
          {["SEC EDGAR", "XBRL company facts", "DuckDB", "Polars", "FastAPI", "Next.js"].map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      </section>

      {/* 3. Finds, reasons, decides */}
      <section aria-labelledby="what-h" className={`${WRAP} py-12`}>
        <h2 id="what-h" className={H2}>
          What it does for you
        </h2>
        <ul className="mt-8 grid gap-5 md:grid-cols-3">
          {(
            [
              ["home-trunks", "It finds", "Screens the whole market on metrics computed from filings, and shows exactly who was removed at each step and why."],
              ["home-teal-mist", "It reasons", `Writes a research report where every figure links to its source${CALLS ? ", and reads earnings calls for hedging and unanswered questions" : ""}.`],
              ["home-tall-trees", "It decides", "Three agents propose, challenge and size each trade. The mandate's limits are enforced in code, and you approve."],
            ] as const
          ).map(([photo, title, body]) => (
            <li key={title}>
              <Backdrop photo={photo} shade="closing" sizes="(min-width: 48rem) 33vw, 100vw" className="rounded-tile ring-1 ring-line">
                <div className="flex min-h-96 flex-col justify-end p-7">
                  <h3 className="font-display text-headline font-medium text-ink">{title}</h3>
                  <p className="mt-2 text-label text-ink">{body}</p>
                </div>
              </Backdrop>
            </li>
          ))}
        </ul>
      </section>

      {/* 4. Five steps */}
      <section aria-labelledby="steps-h" className={`${WRAP} py-16`}>
        <h2 id="steps-h" className={H2}>
          From the whole market to one decision
        </h2>
        <p className="mt-3 max-w-160 text-prose text-ink-soft">Five steps, each on its own page. The panels below are samples about a fictional company.</p>
        <ol className="mt-12 space-y-20">
          <Step n={1} title="Screen" body="Start from every company, add filters, and watch the sieve narrow. Near misses are listed with how far they fell short." href="/screener" cta="Open the screener" photo="screener-floor">
            <ScreenSample />
          </Step>
          <Step n={2} title="Research" body="One report per company. Every figure sits beside the filing or price it came from; the narrative is written over those figures and nothing else." href="/screener" cta="Pick a company to research" photo="research-rings">
            <ResearchSample />
          </Step>
          <Step n={3} title="Pitch" body="Turn a report into a long or short pitch, with the source of every number on the slide and a size taken from the mandate." href="/pitches" cta="Open your pitches" photo="pitch-clearing">
            <PitchSample />
          </Step>
          <Step n={4} title="Debate" body="The analyst proposes, the risk manager pushes back, the portfolio manager sizes. Between turns a pure function checks the mandate; no agent or prompt can override it." href="/fund/room" cta="Open the agent room" photo="room-mushrooms">
            <DebateSample />
          </Step>
          <Step n={5} title="Fund" body="Approved orders fill at the next close. Value is tracked against SPY, and every decision goes into a ledger that can't be edited." href="/fund" cta="Open your fund" photo="fund-canopy">
            <FundSample />
          </Step>
        </ol>
      </section>

      {/* 5. Call reader: hidden while its flag is off (WT-61, DUNE.md D8). */}
      {CALLS && (
        <Backdrop photo="calls-mist" shade="side" className="my-8">
          <section aria-labelledby="calls-h" className={`${WRAP} grid items-center gap-10 py-20 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]`}>
            <div>
              <h2 id="calls-h" className={`${H2} max-w-160`}>
                Hear what management didn&apos;t quite say
              </h2>
              <p className="mt-4 max-w-140 text-prose text-ink">
                The call reader counts hedging, measures tone, and marks questions that went unanswered, against the same company&apos;s earlier calls. For now it reads fictional
                calls written to test it; real companies have no transcript source yet.
              </p>
              <p className="mt-6">
                <Link href="/calls" className={SECONDARY}>
                  Read a call
                </Link>
              </p>
            </div>
            <CallSample />
          </section>
        </Backdrop>
      )}

      {/* 6. Every number has roots */}
      <Backdrop photo="home-fern" shade="side">
        <section aria-labelledby="roots-h" className={`${WRAP} py-20`}>
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="roots-h" className={H2}>
              Every number has roots
            </h2>
            <Provenance kind="real" detail="read from this build" className="text-ink-soft" />
          </div>
          <p className="mt-4 max-w-140 text-prose text-ink">If a number matters, it comes from the source document. A missing value is shown as missing, with the reason, never filled in.</p>
          <Roots />
        </section>
      </Backdrop>

      {/* 7. A day in your fund */}
      <section aria-labelledby="day-h" className={`${WRAP} py-20`}>
        <h2 id="day-h" className={H2}>
          A day in your fund
        </h2>
        <ol className="mt-8 grid gap-6 md:grid-cols-5">
          {[
            ["Morning", "New filings and yesterday's closes are read into a fresh build."],
            ["Then", "Your saved screens run again; companies that joined or dropped out are listed."],
            ["Next", "The agents debate the candidates, each turn checked against its sources."],
            ["When you're ready", "You approve, resize or reject. Nothing is ordered without you."],
            ["At the next close", "Approved orders fill on paper, and the ledger records what happened and why."],
          ].map(([when, what]) => (
            <li key={when} className="border-t border-line-strong pt-4">
              <p className="text-label font-semibold text-ink">{when}</p>
              <p className="mt-1 text-label text-ink-soft">{what}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* 8. Questions it asks */}
      <section aria-labelledby="ask-h" className={`${WRAP} pb-16`}>
        <h2 id="ask-h" className={H2}>
          Questions it asks
        </h2>
        <p className="mt-3 max-w-160 text-prose text-ink-soft">Research asks questions and shows the evidence. Only the fund&apos;s agents decide, and only inside the mandate.</p>
        <ul className="mt-6 flex flex-wrap gap-2.5">
          {[
            "Is the growth coming from price or from volume?",
            "Does free cash flow cover the buyback?",
            "How exposed is it if rates stay high?",
            "Why are receivables growing faster than revenue?",
            ...(CALLS ? ["What did management avoid answering on the last call?"] : []),
            "Who would this screen have missed?",
          ].map((q) => (
            <li key={q} className="rounded-full bg-paper px-4 py-2 text-label text-ink-soft ring-1 ring-line">
              {q}
            </li>
          ))}
        </ul>
      </section>

      {/* 9. Principles */}
      <section aria-labelledby="rules-h" className={`${WRAP} py-12`}>
        <h2 id="rules-h" className={H2}>
          Three rules it never breaks
        </h2>
        <ul className="mt-8 grid gap-5 md:grid-cols-3">
          {[
            ["Numbers come from the source", "Filings first, prices as a labelled second tier. A model never supplies a number."],
            ["Limits are code", "The mandate is enforced by a function when a trade is proposed and again when it is decided. No prompt or setting overrides it."],
            ["Paper only", "Nothing in Glint can move real money. That would need a separate gate that doesn't exist yet."],
          ].map(([t, b]) => (
            <li key={t}>
              <Surface kind="card" className="h-full p-6">
                <h3 className="font-display text-title font-medium text-ink">{t}</h3>
                <p className="mt-2 text-label text-ink-soft">{b}</p>
              </Surface>
            </li>
          ))}
        </ul>
      </section>

      {/* 10. Roadmap */}
      <Backdrop photo="home-river-aerial" shade="side" className="mt-8">
        <section aria-labelledby="road-h" className={`${WRAP} py-20`}>
          <h2 id="road-h" className={H2}>
            Where this is going
          </h2>
          <ol className="mt-8 grid gap-6 md:grid-cols-3">
            {[
              ["Here now", `The screener, company pages, research reports, annual reports in the filing's own words, ${CALLS ? "the call reader, " : ""}the agent room and the fund with its ledger.`],
              ["Being built", "The pitch written out in words, and starting a debate or a report from the page."],
              ["Later, behind gates", "Agents acting on their own inside the mandate, once a track record earns it. Real capital only after a separate, written gate."],
            ].map(([t, b]) => (
              <li key={t} className="rounded-panel bg-paper/80 p-6 ring-1 ring-line">
                <h3 className="font-display text-title font-medium text-ink">{t}</h3>
                <p className="mt-2 text-label text-ink">{b}</p>
              </li>
            ))}
          </ol>
        </section>
      </Backdrop>

      {/* 11. Closing */}
      <Backdrop photo="home-closing" shade="closing">
        <section aria-labelledby="close-h" className={`${WRAP} py-28 text-center`}>
          <h2 id="close-h" className="mx-auto max-w-200 font-display text-headline font-medium text-ink sm:text-display">
            Start with a screen. End with a decision you can explain.
          </h2>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Link href="/screener" className={PRIMARY}>
              Run a screen
            </Link>
            <Link href="/fund" className={SECONDARY}>
              Open your fund
            </Link>
          </div>
          <p className="mt-5 text-label text-ink">Educational tool. Not investment advice. Paper money only.</p>
        </section>
      </Backdrop>
    </main>
  );
}
