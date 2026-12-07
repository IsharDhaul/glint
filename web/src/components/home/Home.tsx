"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import { NullValue } from "@/components/ui/NullValue";
import { PreviewFrame } from "@/components/ui/PreviewFrame";
import { Provenance } from "@/components/ui/Provenance";
import { Surface } from "@/components/ui/Surface";
import { DateText } from "@/components/ui/Type";
import { useMeta, useMetrics } from "@/lib/api/hooks";
import type { ForestPhoto } from "@/lib/forest";
import { formatCount, formatDate } from "@/lib/format";

// Home (docs/design/HANDOFF.md §5, WT-42): the whole forest, top to bottom. Product panels here
// are samples about a fictional company, each labelled Illustrative (principle 13); the only
// real figures are the four in "Every number has roots", read from the build. Nothing on this
// page calls a model, and only the hero's debate moves (motion rule 3).

const PRIMARY = "inline-flex h-11 items-center rounded-control bg-brand px-5 text-prose font-medium text-on-brand transition-colors duration-150 ease-out hover:bg-brand/90";
const SECONDARY = "inline-flex h-11 items-center rounded-control border border-line-strong bg-paper/70 px-5 text-prose text-ink transition-colors duration-150 ease-out hover:border-ink-soft";
const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";
const H2 = "font-display text-headline font-medium text-ink";

const DEBATE: { who: string; tone: string; line: string }[] = [
  { who: "Analyst", tone: "bg-agent-analyst", line: "Proposes 4.0% in QLMR: margins widening for three years, free cash flow covers the buyback." },
  { who: "Mandate check", tone: "bg-ink-soft", line: "2.5% is the most that passes: Industrials would go over the sector limit." },
  { who: "Risk manager", tone: "bg-agent-risk", line: "Accepts 2.5%. Asks what happens if the largest customer, 18% of revenue, leaves." },
  { who: "Portfolio manager", tone: "bg-agent-pm", line: "Approves 2.5%, to review after the next 10-Q." },
  { who: "You", tone: "bg-brand", line: "Approve, resize or reject. Nothing is ordered until you decide." },
];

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
      <Backdrop photo={photo} shade="tile" sizes="(min-width: 64rem) 60vw, 100vw" className="rounded-tile px-5 py-8 ring-1 ring-line sm:px-9 sm:py-11">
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
    { label: "Filings read up to", value: m ? <DateText iso={m.as_of.fundamentals}>{formatDate(m.as_of.fundamentals)}</DateText> : null, note: "SEC XBRL filings are the first tier." },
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
      <Backdrop photo="home-hero" shade="header" priority className="-mt-shell">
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
              ["home-teal-mist", "It reasons", "Writes a research report where every figure links to its source, and reads earnings calls for hedging and unanswered questions."],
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
            <Sample detail="a sample screen">
              <ol className="grid gap-2 sm:grid-cols-3">
                {[
                  ["Universe", "4,812", "companies"],
                  ["ROIC at least 15%", "611", "removes 4,201"],
                  ["Net debt under 2x EBITDA", "388", "removes 223"],
                ].map(([label, n, sub]) => (
                  <li key={label} className="rounded-control bg-well p-3">
                    <p className="text-meta text-ink-soft">{label}</p>
                    <p className="num text-figure font-semibold text-ink">{n}</p>
                    <p className="text-meta text-muted">{sub}</p>
                  </li>
                ))}
              </ol>
            </Sample>
          </Step>
          <Step n={2} title="Research" body="One report per company. Every figure sits beside the filing or price it came from; the narrative is written over those figures and nothing else." href="/screener" cta="Pick a company to research" photo="research-rings">
            <Sample detail="a sample report about a fictional company">
              <p className="font-display text-title text-ink">QLMR Quillmere Instruments</p>
              <ul className="mt-2 divide-y divide-line border-y border-line">
                <Row a="Operating margin" b="18.4%" sub="Glint metric, trailing twelve months" />
                <Row a="Revenue, fiscal year" b="$2.31B" sub="Filing line item, 10-K" />
                <Row a="Largest customer" b="18% of revenue" sub="Filing text, customers at 10% or more" />
              </ul>
            </Sample>
          </Step>
          <Step n={3} title="Pitch" body="Turn a report into a long or short pitch, with the source of every number on the slide and a size taken from the mandate." href="/pitches" cta="See what the pitch page will hold" photo="pitch-clearing">
            <Sample detail="a sample slide">
              <div className="dotted-canvas rounded-control p-4">
                <div className="rounded-control bg-paper p-4 ring-1 ring-line">
                  <p className="text-meta text-muted">Long, 2.5% of the fund</p>
                  <p className="mt-1 font-display text-title text-ink">Margins are widening and the buyback is paid from cash</p>
                  <p className="mt-2 text-meta text-ink-soft">3 figures on this slide, each with its source</p>
                </div>
              </div>
            </Sample>
          </Step>
          <Step n={4} title="Debate" body="The analyst proposes, the risk manager pushes back, the portfolio manager sizes. Between turns a pure function checks the mandate; no agent or prompt can override it." href="/fund/room" cta="See what the agent room will hold" photo="room-mushrooms">
            <Sample detail="a sample mandate check">
              <ul className="space-y-3 text-label">
                {[
                  ["Single name", "2.5% of a 15.0% limit", "w-1/6"],
                  ["Sector: Industrials", "34.1% of a 35.0% limit", "w-11/12"],
                  ["Cash after the trade", "9.2%, floor 5.0%", "w-1/4"],
                ].map(([label, text, w]) => (
                  <li key={label}>
                    <p className="flex justify-between gap-3">
                      <span className="text-ink">{label}</span>
                      <span className="num text-ink-soft">{text}</span>
                    </p>
                    <div aria-hidden className="mt-1 h-2 overflow-hidden rounded-full bg-well ring-1 ring-line ring-inset">
                      <div className={`h-full rounded-full bg-ink-soft ${w}`} />
                    </div>
                  </li>
                ))}
              </ul>
            </Sample>
          </Step>
          <Step n={5} title="Fund" body="Approved orders fill at the next close. Value is tracked against SPY, and every decision goes into a ledger that can't be edited." href="/fund" cta="Open your fund" photo="home-tall-trees">
            <Sample detail="a sample fund">
              <ul className="grid gap-4 sm:grid-cols-3">
                {[
                  ["Fund value", "$1.04M"],
                  ["Against SPY", "1.8 pp ahead"],
                  ["Drawdown", "−3.1%"],
                ].map(([label, v]) => (
                  <li key={label}>
                    <p className="text-meta text-muted">{label}</p>
                    <p className="num text-figure font-semibold text-ink">{v}</p>
                  </li>
                ))}
              </ul>
            </Sample>
          </Step>
        </ol>
      </section>

      {/* 5. Call reader */}
      <Backdrop photo="calls-mist" shade="side" className="my-8">
        <section aria-labelledby="calls-h" className={`${WRAP} py-20`}>
          <h2 id="calls-h" className={`${H2} max-w-160`}>
            Hear what management didn&apos;t quite say
          </h2>
          <p className="mt-4 max-w-140 text-prose text-ink">
            The call reader counts hedging, measures tone, and marks questions that went unanswered, against the same company&apos;s earlier calls. For now it reads fictional calls
            written to test it; real companies have no transcript source yet.
          </p>
          <p className="mt-6">
            <Link href="/calls" className={SECONDARY}>
              Read a call
            </Link>
          </p>
        </section>
      </Backdrop>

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
            "What did management avoid answering on the last call?",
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
              ["Here now", "The screener, company pages, research reports, the call reader and the fund with its ledger."],
              ["Being built", "The agent room, pitch decks, and the annual report read from most to least important."],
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
