"use client";

import type { CSSProperties, ReactNode } from "react";
import { useExhibitPlayed } from "@/components/ui/Exhibit";
import { Provenance } from "@/components/ui/Provenance";
import { DateText, Ticker } from "@/components/ui/Type";
import { formatCount, formatDate, formatFrac, formatUsd } from "@/lib/format";
import { AMBIENT, DURATION } from "@/lib/motion/tokens";
import { Count } from "./Count";
import { SAMPLE, biggestCut, buildDate } from "./sample";

// What each exhibit plays (MOTION.md §7, docs/decisions/WT-59.md): the funnel's bars fill left to
// right 60 ms apart and its counts run up; the report's cited figure underlines; the slide's bars
// rise; the debate's three turns arrive in order. Before it plays an exhibit shows its frame, its
// title and its words; on the server, under reduced motion and once played, it shows its end.
//
// Only transform and opacity change. Each moving part carries `group-data-played/exhibit:` so the
// exhibit's own `data-played` attribute decides, with no re-render per part.

/** One bar or turn after another, this far apart (MOTION.md §7: "60 ms apart"). */
const BAR_GAP = 60;
const after = (ms: number): CSSProperties => ({ transitionDelay: `${ms}ms` });
const RISE = "transition-[opacity,translate,scale] duration-(--dur-slow) ease-(--ease-enter)";

function Frame({ title, aside, children, source }: { title: ReactNode; aside: ReactNode; children: ReactNode; source: ReactNode }) {
  return (
    <div className="flex flex-col gap-4 p-5 sm:p-6.5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="font-display text-section font-semibold text-ink">{title}</p>
        <p className="text-meta text-muted">{aside}</p>
      </div>
      {children}
      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <Provenance kind="illustrative" detail={source} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------- screen

export function ScreenSample() {
  const played = useExhibitPlayed();
  const s = SAMPLE.screen;
  const universe = s.funnel[0]?.remaining ?? 0;
  const cut = biggestCut(s.funnel);
  return (
    <Frame
      title={s.name}
      aside={
        <>
          Build <DateText iso={buildDate(s.build_id)}>{buildDate(s.build_id)}</DateText>
        </>
      }
      source={<>the preset run on a real build, frozen on {formatDate(SAMPLE.made_at)}</>}
    >
      <ol aria-label="Companies left after each filter" className="grid gap-2">
        {s.funnel.map((step, i) => (
          <li key={step.label} className="grid grid-cols-[minmax(0,11rem)_minmax(0,1fr)_auto] items-center gap-3 text-label">
            <span className="truncate text-ink-soft">{step.label}</span>
            <span aria-hidden className="h-2 overflow-hidden rounded-full bg-well">
              <span className="block h-full" style={{ width: `${Math.max(1.5, (step.remaining / Math.max(1, universe)) * 100)}%` }}>
                <span
                  className={`block h-full origin-left scale-x-0 rounded-full bg-brand transition-[scale] duration-(--dur-slow) ease-(--ease-enter) group-data-played/exhibit:scale-x-100 ${i === 0 ? "bg-brand-soft/70" : ""}`}
                  style={after(i * BAR_GAP)}
                />
              </span>
            </span>
            <span className="num w-14 text-right text-ink opacity-0 transition-opacity duration-(--dur-base) group-data-played/exhibit:opacity-100" style={after(i * BAR_GAP)}>
              <Count value={step.remaining} format={(v) => formatCount(Math.round(v))} run={played} delay={i * BAR_GAP} />
            </span>
          </li>
        ))}
      </ol>
      {cut && (
        <p className="text-label text-ink-soft">
          {cut.label.replace(/ [≥≤].*$/, "")} removes the most: <span className="num text-ink">{formatCount(cut.removed)}</span> companies,{" "}
          <span className="num text-ink">{formatCount(cut.removed_missing)}</span> of them with no value to test, which the screener lists as missing.
        </p>
      )}
      <table className="w-full text-label">
        <caption className="sr-only">
          {formatCount(s.rows.length)} of the {formatCount(s.total)} that pass
        </caption>
        <thead>
          <tr className="text-meta text-muted">
            <th scope="col" className="pb-1 text-left font-normal">
              {formatCount(s.total)} pass · first {formatCount(s.rows.length)}
            </th>
            <th scope="col" className="pb-1 text-right font-normal">
              ROIC
            </th>
            <th scope="col" className="pb-1 text-right font-normal">
              Gross margin
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {s.rows.map((r) => (
            <tr key={r.ticker} className={r.ticker === SAMPLE.company.ticker ? "text-ink" : "text-ink-soft"}>
              <td className="py-1.5">
                <Ticker>{r.ticker}</Ticker> <span className="ml-1">{r.name}</span>
              </td>
              <td className="num py-1.5 text-right">{formatFrac(r.roic)}</td>
              <td className="num py-1.5 text-right">{formatFrac(r.gross_margin)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Frame>
  );
}

// ---------------------------------------------------------------------------------------- report

/** A figure from the report, cited. `lead` underlines when the exhibit plays. */
function Cited({ children, lead = false }: { children: ReactNode; lead?: boolean }) {
  return (
    <span className="num relative font-semibold whitespace-nowrap text-ink">
      {children}
      {lead && (
        <span
          aria-hidden
          className="absolute inset-x-0 -bottom-0.5 h-0.5 origin-left scale-x-0 rounded-full bg-hand transition-[scale] duration-(--dur-slow) ease-(--ease-enter) group-data-played/exhibit:scale-x-100"
          style={after(DURATION.base)}
        />
      )}
    </span>
  );
}

export function ReportSample() {
  const r = SAMPLE.report;
  const c = r.claims;
  const roic = c["metric.roic"]!;
  const sbc = c["metric.sbc_to_revenue"]!;
  const buybacks = c["line.buybacks.ttm"]!;
  const fcf = c["line.fcf.ttm"]!;
  return (
    <Frame
      title={`Research report: ${SAMPLE.company.name}`}
      aside={
        <>
          Build <DateText iso={buildDate(r.build_id)}>{buildDate(r.build_id)}</DateText>
        </>
      }
      source={<>figures from the stored {SAMPLE.company.ticker} report, cited as it cites them; the sentences are Glint&apos;s</>}
    >
      <p className="text-prose text-ink-soft sm:text-section">
        {SAMPLE.company.name}&apos;s return on invested capital was <Cited lead>{formatFrac(roic.value)}</Cited>. Stock pay ran at <Cited>{formatFrac(sbc.value)}</Cited> of revenue, and buybacks took{" "}
        <Cited>{formatUsd(buybacks.value)}</Cited> of <Cited>{formatUsd(fcf.value)}</Cited> in free cash flow over the last twelve months. How long can buybacks run this close to free cash flow?
      </p>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 rounded-control bg-well px-4 py-3 text-meta">
        <dt className="text-muted">Source</dt>
        <dd className="text-ink">
          ROIC, {roic.basis === "ttm" ? "trailing twelve months" : `${roic.basis} basis`}, period to <DateText iso={roic.period_end}>{formatDate(roic.period_end)}</DateText>
        </dd>
        <dt className="text-muted">Filing</dt>
        <dd className="num text-ink">
          {roic.accession}, filed <DateText iso={roic.filed}>{formatDate(roic.filed)}</DateText>
        </dd>
      </dl>
    </Frame>
  );
}

// ----------------------------------------------------------------------------------------- pitch

/** The first `n` sentences of a model's words, cut at a full stop followed by a space. Verbatim. */
export function sentences(text: string, n: number): string {
  // A sentence ends at a full stop followed by a space and a capital, so "11.6x" never cuts one.
  return text.split(/(?<=\.)\s+(?=[A-Z])/).slice(0, n).join(" ");
}

export function PitchSample() {
  const p = SAMPLE.pitch;
  const max = Math.max(...p.revenue.map((y) => y.value));
  const side = p.direction === "long" ? "long" : "short";
  return (
    <Frame
      title={`${SAMPLE.company.name}, ${side} pitch`}
      aside={
        <>
          Slide <span className="num">{formatCount(p.slide.index)}</span> of <span className="num">{formatCount(p.slide.of)}</span>
        </>
      }
      source={<>Nebula&apos;s words (its first two sentences), checked against the report&apos;s figures; revenue from the annual reports</>}
    >
      <div className="rounded-control bg-well p-4 sm:p-5">
        <p className="font-display text-title font-semibold text-ink">{p.slide.title}</p>
        <p className="mt-2 text-label text-ink-soft">{sentences(p.slide.text, 2)}</p>
        <figure className="mt-4">
          <figcaption className="text-meta text-muted">Revenue by fiscal year</figcaption>
          <ol className="mt-2 grid h-28 grid-cols-5 items-end gap-2">
            {p.revenue.map((y, i) => (
              <li key={y.period_end} className="flex h-full flex-col justify-end gap-1">
                <span className="num text-center text-meta text-ink-soft">{formatUsd(y.value)}</span>
                <span className="block w-full" style={{ height: `${(y.value / max) * 70}%` }}>
                  <span
                    aria-hidden
                    className="block h-full origin-bottom scale-y-0 rounded-t-[4px] bg-brand transition-[scale] duration-(--dur-slow) ease-(--ease-enter) group-data-played/exhibit:scale-y-100"
                    style={after(i * BAR_GAP)}
                  />
                </span>
                <span className="num text-center text-meta text-muted">FY{y.period_end.slice(0, 4)}</span>
              </li>
            ))}
          </ol>
        </figure>
      </div>
      <p className="text-label text-ink-soft">
        Largest size the mandate allows: <span className="num font-semibold text-ink">{formatFrac(p.max_size)}</span>
      </p>
    </Frame>
  );
}

// ---------------------------------------------------------------------------------------- debate

const AGENT: Record<string, { name: string; dot: string }> = {
  analyst: { name: "Analyst", dot: "bg-agent-analyst" },
  risk: { name: "Risk manager", dot: "bg-agent-risk" },
  pm: { name: "Portfolio manager", dot: "bg-agent-pm" },
};

export function DebateSample() {
  const d = SAMPLE.debate;
  return (
    <Frame
      title={`Proposal: ${d.action} ${SAMPLE.company.name}`}
      aside={
        <>
          Recorded <DateText iso={d.created_at}>{formatDate(d.created_at)}</DateText>
        </>
      }
      source={<>the agents&apos; words, the first sentence of each turn, verbatim</>}
    >
      <ol className="grid gap-2">
        {d.turns.map((t, i) => {
          const a = AGENT[t.agent] ?? { name: t.agent, dot: "bg-ink-soft" };
          return (
            <li
              key={t.agent}
              className={`rounded-control bg-well px-4 py-3 ${RISE} translate-y-1.5 opacity-0 group-data-played/exhibit:translate-y-0 group-data-played/exhibit:opacity-100`}
              style={after(i * AMBIENT.sceneWordGap * 2)}
            >
              <p className="flex items-center gap-2 text-meta">
                <span aria-hidden className={`size-2 rounded-full ${a.dot}`} />
                <span className="font-semibold text-ink">{a.name}</span>
                {t.size !== null && <span className="num ml-auto text-ink-soft">{formatFrac(t.size)}</span>}
              </p>
              <p className="mt-1 text-label text-ink-soft">{t.text}</p>
            </li>
          );
        })}
      </ol>
      <div
        className={`flex flex-wrap items-center gap-x-4 gap-y-1 text-label ${RISE} opacity-0 group-data-played/exhibit:opacity-100`}
        style={after(d.turns.length * AMBIENT.sceneWordGap * 2)}
      >
        <span className="text-ink-soft">
          Passed <span className="num text-ink">{formatCount(d.checks.passed)}</span> of <span className="num text-ink">{formatCount(d.checks.limits)}</span> mandate checks
        </span>
        <span className="ml-auto rounded-control bg-well px-3 py-1 text-ink">
          You {d.decision.outcome === "approve" ? "approved" : d.decision.outcome} <span className="num font-semibold">{formatFrac(d.decision.size)}</span>
        </span>
      </div>
    </Frame>
  );
}
