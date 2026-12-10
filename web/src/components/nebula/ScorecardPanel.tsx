"use client";

import Link from "next/link";
import { type ReactNode, useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { NullValue } from "@/components/ui/NullValue";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id } from "@/components/ui/Type";
import { formatCount, formatDate, formatFrac, formatUsd } from "@/lib/format";
import { useScorecard } from "./api";
import { afterTitle, type Book, type BookId, chartLines, debateCounts, NOTICE_TITLE, type Notice, orderedBooks, type Scorecard, type ScoreValue, scoreText, sortNotices } from "./scorecard";

/** A figure from the scorecard, or its null with the engine's reason (principle 3). */
function Score({ v, gap = false }: { v: ScoreValue; gap?: boolean }) {
  const text = scoreText(v, { gap });
  return text === null ? <NullValue note={v.note} /> : <span className="num">{text}</span>;
}

/** One notice: its title in words, then the engine's own sentence. */
function NoticeLine({ n, book }: { n: Notice; book?: string }) {
  return (
    <li data-notice={n.code} className="text-label text-ink-soft">
      <span className="font-semibold text-ink">
        {book ? `${book}: ` : ""}
        {NOTICE_TITLE[n.code]}.
      </span>{" "}
      {afterTitle(n.message, NOTICE_TITLE[n.code])}
    </li>
  );
}

/** A labelled fold: closed to start, open by keyboard or pointer. */
function Fold({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="border-t border-line pt-2">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 py-1 text-label text-ink-soft hover:text-ink">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="text-muted" />
        {label}
      </button>
      <div id={id} hidden={!open} className="pt-2 pb-1">
        {children}
      </div>
    </div>
  );
}

// The fund carries the accent; every other line is ink, told apart by its dash and named in the key.
const STROKE: Record<BookId, { cls: string; dash?: string; width: number }> = {
  fund: { cls: "stroke-brand", width: 2.25 },
  spy: { cls: "stroke-ink-soft", width: 1.5 },
  equal_weight_screen: { cls: "stroke-muted", dash: "6 4", width: 1.5 },
  screen_rules: { cls: "stroke-muted", dash: "1.5 3.5", width: 1.75 },
};

const W = 600;
const H = 220;

/** Each book's value in dollars, one line each; the label says what the lines are. */
function BooksChart({ books, caption }: { books: Book[]; caption: Notice | null }) {
  const labelId = useId();
  const c = chartLines(books, W, H);
  if (c.lines.length === 0 || !c.first || !c.last) return <p className="text-label text-ink-soft">No session processed yet, so there are no lines to draw.</p>;
  const summary = c.lines.map((l) => `${l.label} ${l.last ? formatUsd(l.last.value) : "no value"}`).join("; ");
  return (
    <figure className="rounded-control bg-well p-3 ring-1 ring-line" aria-labelledby={labelId}>
      <figcaption id={labelId} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="text-label font-semibold text-ink">Shadow books, not a backtest</span>
        <span className="text-meta text-muted">Value of each book in dollars, at each close</span>
      </figcaption>
      <div className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2">
        <div className="flex flex-col justify-between py-0.5 text-right text-meta text-muted" aria-hidden>
          <span className="num">{formatUsd(c.max)}</span>
          <span className="num">{formatUsd(c.min)}</span>
        </div>
        <svg role="img" aria-label={`Value of each book from ${formatDate(c.first)} to ${formatDate(c.last)}. At the last close: ${summary}.`} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-56 w-full overflow-visible">
          {/* Later books first, so the fund is drawn on top. */}
          {[...c.lines].reverse().map((l) => {
            const s = STROKE[l.id] ?? STROKE.spy;
            return <path key={l.id} data-line={l.id} d={l.d} fill="none" className={s.cls} strokeWidth={s.width} strokeDasharray={s.dash} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />;
          })}
        </svg>
        <span />
        <div className="flex justify-between text-meta text-muted">
          <DateText iso={c.first}>{formatDate(c.first)}</DateText>
          <DateText iso={c.last}>{formatDate(c.last)}</DateText>
        </div>
      </div>
      <ul aria-label="Key" className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5">
        {c.lines.map((l) => {
          const s = STROKE[l.id] ?? STROKE.spy;
          return (
            <li key={l.id} data-key={l.id} className="flex items-center gap-2 text-meta text-ink-soft">
              <svg aria-hidden width="22" height="8" viewBox="0 0 22 8">
                <line x1="1" y1="4" x2="21" y2="4" className={s.cls} strokeWidth={s.width + 0.5} strokeDasharray={s.dash} strokeLinecap="round" />
              </svg>
              <span className={l.id === "fund" ? "font-semibold text-ink" : ""}>{l.label}</span>
              {l.last && <span className="num text-ink">{formatUsd(l.last.value)}</span>}
            </li>
          );
        })}
      </ul>
      {caption && <p className="mt-3 max-w-prose text-meta text-muted">{caption.message}</p>}
    </figure>
  );
}

type Column = { key: "total_return" | "excess_return_vs_spy" | "volatility" | "max_drawdown" | "sharpe" | "sortino" | "weekly_turnover"; label: string; gap?: boolean };
const COLUMNS: readonly Column[] = [
  { key: "total_return", label: "Return" },
  { key: "excess_return_vs_spy", label: "Against SPY", gap: true },
  { key: "volatility", label: "Volatility" },
  { key: "max_drawdown", label: "Worst drawdown" },
  { key: "sharpe", label: "Sharpe" },
  { key: "sortino", label: "Sortino" },
  { key: "weekly_turnover", label: "Turnover a week" },
];

/** One row per book, the fund marked; each figure as the engine gave it. */
function BooksTable({ books }: { books: Book[] }) {
  return (
    <div role="region" aria-label="Each book's figures" tabIndex={0} className="overflow-x-auto rounded-control bg-well ring-1 ring-line focus-visible:ring-2 focus-visible:ring-hand">
      <table className="w-full min-w-176 text-left text-label">
        <thead>
          <tr className="border-b border-line text-meta text-muted">
            <th scope="col" className="px-3 py-2 font-normal">
              Book
            </th>
            {COLUMNS.map((c) => (
              <th key={c.key} scope="col" className="px-3 py-2 text-right font-normal">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {books.map((b) => (
            <tr key={b.id} data-book={b.id} className="border-b border-line last:border-b-0">
              <th scope="row" className={`px-3 py-2 font-normal ${b.id === "fund" ? "font-semibold text-ink" : "text-ink-soft"}`}>
                <span className="flex items-center gap-2">
                  <span aria-hidden className={`h-3 w-1 rounded-full ${b.id === "fund" ? "bg-brand" : "bg-transparent"}`} />
                  {b.label}
                </span>
              </th>
              {COLUMNS.map((c) => (
                <td key={c.key} className={`px-3 py-2 text-right ${b.id === "fund" ? "text-ink" : "text-ink-soft"}`}>
                  {c.key === "excess_return_vs_spy" && b.id === "spy" ? (
                    <span className="text-muted">
                      <span aria-hidden>·</span>
                      <span className="sr-only">Not applicable: SPY against itself</span>
                    </span>
                  ) : (
                    <Score v={b[c.key]} gap={c.gap} />
                  )}
                  {c.key === "sharpe" && b.sharpe.value !== null && b.sharpe_standard_error.value !== null && (
                    <span className="block text-meta text-muted">
                      standard error <Score v={b.sharpe_standard_error} />
                    </span>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Every figure's definition, as the engine states it (principle 2). */
function Definitions({ books }: { books: Book[] }) {
  const first = books[0];
  if (!first) return null;
  const rows: [string, string][] = [...COLUMNS.map((c) => [c.label, first[c.key].definition] as [string, string]), ["Standard error", first.sharpe_standard_error.definition]];
  return (
    <dl className="grid gap-x-6 gap-y-2 text-meta sm:grid-cols-[10rem_minmax(0,1fr)]">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-soft">{k}</dt>
          <dd className="text-muted">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The saved-screen runs a shadow book followed, and for how many sessions (N2). */
function Runs({ books }: { books: Book[] }) {
  const screens = books.filter((b) => (b.runs ?? []).length > 0);
  if (screens.length === 0) return <p className="text-label text-muted">No shadow book has followed a screen run yet.</p>;
  return (
    <div className="space-y-4">
      {screens.map((b) => (
        <section key={b.id} aria-label={`Runs ${b.label} followed`}>
          <h4 className="text-label font-semibold text-ink">{b.label}</h4>
          <ul className="mt-1 space-y-0.5 text-meta text-ink-soft">
            {(b.runs ?? []).map((r) => (
              <li key={`${r.run_id}-${r.first_session}`}>
                {r.screen_name}, run <DateText iso={r.run_at}>{formatDate(r.run_at)}</DateText> on build <Id>{r.build_id}</Id>: used for <span className="num">{formatCount(r.sessions)}</span> {r.sessions === 1 ? "session" : "sessions"}
                {r.carried_forward > 0 && (
                  <>
                    {" "}
                    (<span className="num">{formatCount(r.carried_forward)}</span> carried forward)
                  </>
                )}
                {!r.ranked && ", stored without its rank order"}.
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="text-meta text-muted">
        The runs are your saved screens&apos; stored results; a screen is never run again on a past build to fill a gap.{" "}
        <Link href="/saved" className="text-brand underline underline-offset-2">
          Saved screens
        </Link>
      </p>
    </div>
  );
}

/** A process figure with its definition beneath it. */
function ProcessFigure({ label, v }: { label: string; v: ScoreValue }) {
  return (
    <div data-process={label}>
      <dt className="text-label text-ink-soft">{label}</dt>
      <dd className="mt-1 text-figure font-semibold text-ink">
        <Score v={v} />
      </dd>
      {v.value === null && v.note?.message && <dd className="mt-1 text-meta text-ink-soft">{v.note.message}.</dd>}
      <dd className="mt-1 text-meta text-muted">{v.definition}</dd>
    </div>
  );
}

/** How Nebula decides, from the fund's own rows. Shown by default: what a decision costs and how often the guard rails stepped in. */
function Process({ sc }: { sc: Scorecard }) {
  const p = sc.process;
  const counts = debateCounts(p.debates);
  return (
    <section aria-labelledby="scorecard-process" className="space-y-4">
      <h3 id="scorecard-process" className="text-section font-semibold text-ink">
        How Nebula decides
      </h3>
      <p className="text-label text-ink-soft">
        <span className="num font-semibold text-ink">{formatCount(p.decisions)}</span> {p.decisions === 1 ? "decision" : "decisions"} by you or the portfolio manager.{" "}
        {counts.length === 0 ? (
          "No debate has ended yet."
        ) : (
          <>
            Debates:{" "}
            {counts.map((c, i) => (
              <span key={c.key} data-debates={c.key}>
                <span className="num text-ink">{formatCount(c.n)}</span> {c.word}
                {i < counts.length - 1 ? ", " : "."}
              </span>
            ))}
          </>
        )}
      </p>
      <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
        <ProcessFigure label="Turns withheld" v={p.withheld_turn_rate} />
        <ProcessFigure label="Orders cut by the mandate" v={p.orders_cut} />
        <ProcessFigure label="Average holding" v={p.average_holding_sessions} />
        <ProcessFigure label="Model cost per decision" v={p.cost_per_decision} />
      </dl>
    </section>
  );
}

/** Model cost by month, and in all. */
function Costs({ sc }: { sc: Scorecard }) {
  const p = sc.process;
  return (
    <div className="space-y-2">
      <p className="text-label text-ink-soft">
        In all: <Score v={p.cost_total} />. <span className="text-muted">{p.cost_total.definition}</span>
      </p>
      {p.cost_by_month.length > 0 && (
        <table className="text-label">
          <caption className="sr-only">Model cost by month</caption>
          <thead>
            <tr className="text-meta text-muted">
              <th scope="col" className="py-1 pr-6 text-left font-normal">
                Month
              </th>
              <th scope="col" className="py-1 pr-6 text-right font-normal">
                Cost
              </th>
              <th scope="col" className="py-1 text-right font-normal">
                Model calls
              </th>
            </tr>
          </thead>
          <tbody>
            {p.cost_by_month.map((m) => (
              <tr key={m.month} className="border-t border-line">
                <th scope="row" className="num py-1 pr-6 text-left font-normal text-ink-soft">
                  {m.month}
                </th>
                <td className="num py-1 pr-6 text-right text-ink">{formatUsd(m.cost_usd)}</td>
                <td className="num py-1 text-right text-ink-soft">{formatCount(m.calls)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** Conviction against outcome at the review horizon; labelled as the engine labels it. */
function Calibration({ sc, notice }: { sc: Scorecard; notice: Notice | null }) {
  const c = sc.calibration;
  return (
    <div className="space-y-2">
      <p className="text-label font-semibold text-ink">{c.label}</p>
      {notice && <p className="max-w-prose text-label text-ink-soft">{afterTitle(notice.message, c.label)}</p>}
      <p className="text-meta text-muted">
        <span className="num">{formatCount(c.matured)}</span> matured {c.matured === 1 ? "decision" : "decisions"}, judged <span className="num">{formatCount(c.horizon_days)}</span> days after each.
      </p>
      {c.method === "brier" && c.brier && (
        <p className="text-label text-ink-soft">
          Brier score <Score v={c.brier} />
          {c.brier_always_half && (
            <>
              ; always answering one half would score <Score v={c.brier_always_half} />
            </>
          )}
          . <span className="text-muted">{c.brier.definition}</span>
        </p>
      )}
      {c.buckets.length > 0 && (
        <table className="text-label">
          <caption className="sr-only">{c.label}: matured decisions by conviction</caption>
          <thead>
            <tr className="text-meta text-muted">
              <th scope="col" className="py-1 pr-6 text-left font-normal">
                Conviction
              </th>
              <th scope="col" className="py-1 pr-6 text-right font-normal">
                Matured
              </th>
              <th scope="col" className="py-1 pr-6 text-right font-normal">
                Beat SPY
              </th>
              <th scope="col" className="py-1 text-right font-normal">
                Share
              </th>
            </tr>
          </thead>
          <tbody>
            {c.buckets.map((b) => (
              <tr key={`${b.low}-${b.high}`} className="border-t border-line">
                <th scope="row" className="num py-1 pr-6 text-left font-normal text-ink-soft">
                  {formatFrac(b.low)} to {formatFrac(b.high)}
                </th>
                <td className="num py-1 pr-6 text-right text-ink-soft">{formatCount(b.matured)}</td>
                <td className="num py-1 pr-6 text-right text-ink-soft">{formatCount(b.beat_spy)}</td>
                <td className="py-1 text-right text-ink">
                  <Score v={b.share_beat_spy} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {c.buckets[0] && <p className="max-w-prose text-meta text-muted">{c.buckets[0].share_beat_spy.definition}</p>}
    </div>
  );
}

/**
 * Nebula's record (WT-69 step 1, NEBULA.md N1): the fund against SPY and the two shadow books,
 * the process beneath, and the scorecard's own notices in words. Mounted on WT-62's fund page.
 * Every figure is the engine's (`GET /api/fund/scorecard`); nothing is recomputed here.
 */
export function ScorecardPanel() {
  const q = useScorecard();
  const titleId = useId();
  const sc = q.data?.scorecard;
  const books = sc ? orderedBooks(sc.books) : [];
  const notices = sc ? sortNotices(sc.notices) : null;
  const label = (id: string) => books.find((b) => b.id === id)?.label ?? id;
  return (
    <Reveal as="section" aria-labelledby={titleId} className="relative hover:z-1 focus-within:z-1" data-panel="scorecard">
      <div className="space-y-5 rounded-panel border border-line bg-paper p-5 shadow-card">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 id={titleId} className="font-display text-title font-medium text-ink">
            Scorecard
          </h2>
          {sc && (
            <p className="text-meta text-muted">
              Price return only. From <DateText iso={sc.inception}>{formatDate(sc.inception)}</DateText>
              {sc.session && (
                <>
                  {" "}
                  to <DateText iso={sc.session}>{formatDate(sc.session)}</DateText>
                </>
              )}
              : <span className="num">{formatCount(sc.sessions)}</span> {sc.sessions === 1 ? "session" : "sessions"}, <span className="num">{formatCount(sc.days)}</span> {sc.days === 1 ? "day" : "days"}.
            </p>
          )}
        </div>
        {q.error ? (
          <ErrorState source="The scorecard" onRetry={() => void q.refetch()} />
        ) : !sc || !notices ? (
          <Skeleton shape="block" className="h-72" />
        ) : (
          <>
            {notices.tooEarly && (
              <div role="note" data-notice="too_early" className="rounded-control bg-raised px-4 py-3 ring-1 ring-line-strong">
                <p className="text-section font-semibold text-ink">{NOTICE_TITLE.too_early}</p>
                <p className="mt-1 max-w-prose text-label text-ink-soft">{afterTitle(notices.tooEarly.message, NOTICE_TITLE.too_early)}</p>
              </div>
            )}
            <BooksChart books={books} caption={notices.shadow} />
            <BooksTable books={books} />
            {(notices.books.length > 0 || notices.other.length > 0) && (
              <ul aria-label="Notes on the books" className="space-y-1.5">
                {notices.books.map((n, i) => (
                  <NoticeLine key={`${n.code}-${n.book}-${i}`} n={n} book={label(n.book!)} />
                ))}
                {notices.other.map((n, i) => (
                  <NoticeLine key={`${n.code}-${i}`} n={n} />
                ))}
              </ul>
            )}
            <Fold label="How each figure is defined">
              <Definitions books={books} />
            </Fold>
            <Fold label="Screen runs the shadow books followed">
              <Runs books={books} />
            </Fold>
            <Process sc={sc} />
            <Fold label="Model cost by month">
              <Costs sc={sc} />
            </Fold>
            <Fold label="Conviction against outcome">
              <Calibration sc={sc} notice={notices.conviction} />
            </Fold>
            <p className="text-meta text-muted">
              Computed by the engine when this page reads it, from the fund&apos;s ledger below, the build&apos;s prices and your saved screens&apos; stored runs. Nothing is stored for the shadow books. Build{" "}
              <Id>{q.data!.build_id}</Id>.
            </p>
          </>
        )}
      </div>
    </Reveal>
  );
}
