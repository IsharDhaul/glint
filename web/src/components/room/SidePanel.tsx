"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Icon } from "@/components/ui/Icon";
import { DateText, Id } from "@/components/ui/Type";
import { sourceHref } from "@/lib/company";
import { formatCount, formatDateEt, formatDateTimeEt, formatFrac } from "@/lib/format";
import { type Debate, stageLabel } from "@/lib/room";
import { AGENT_NAME, checkedAt, gauges, latestCheck, plan, type PlanState, type Report, runFacts } from "./session";

function Block({ title, children, label }: { title: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label ?? title} className="border-t border-line pt-4 first:border-t-0 first:pt-0">
      <h2 className="text-section font-semibold text-ink">{title}</h2>
      <div className="mt-2.5">{children}</div>
    </section>
  );
}

// Each state has a mark and words, so none rides on the mark alone.
const STATE_WORD: Record<PlanState, string> = { done: "done", current: "now", pending: "to come", skipped: "skipped", failed: "stopped here", stopped: "not reached" };

function StateMark({ state }: { state: PlanState }) {
  if (state === "done") return <Icon name="check" weight={600} className="text-up" />;
  if (state === "failed") return <Icon name="warning" weight={600} className="text-neg" />;
  if (state === "current") return <span aria-hidden className="inline-block size-2.5 rounded-full border-2 border-hand bg-hand/30" />;
  if (state === "skipped") return <span aria-hidden className="inline-block h-px w-2.5 bg-muted" />;
  return <span aria-hidden className="inline-block size-2.5 rounded-full border border-line-strong" />;
}

/** The order of play, ticking as events arrive (brief step 4). */
export function Plan({ debate }: { debate: Debate }) {
  return (
    <ol aria-label="The plan" className="space-y-1">
      {plan(debate).map((s) => (
        <li key={s.key} data-plan={s.key} data-state={s.state} className="grid grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-x-2.5 py-0.5 text-label">
          <span className="flex justify-center">
            <StateMark state={s.state} />
          </span>
          <span className={s.state === "current" ? "font-semibold text-ink" : s.state === "done" ? "text-ink-soft" : s.state === "failed" ? "font-semibold text-ink" : "text-muted"}>
            {s.label}
            <span className="sr-only">, {STATE_WORD[s.state]}</span>
          </span>
          <span className="text-meta text-muted">{s.note ?? (s.state === "skipped" || s.state === "stopped" ? STATE_WORD[s.state] : "")}</span>
        </li>
      ))}
    </ol>
  );
}

const LIMIT_NAME: Record<string, string> = {
  single_name: "Single name",
  sector: "Sector",
  cash_floor: "Cash",
  order_vs_adv: "Order against volume",
  daily_turnover: "Trading today",
  no_shorts: "No shorts",
  stale_price: "Fresh price",
  drawdown_brake: "Drawdown brake",
};

/** The mandate at the checked size, limit by limit: bars where the limit has a scale. */
function Mandate({ debate }: { debate: Debate }) {
  const c = latestCheck(debate);
  if (!c) return <p className="text-label text-muted">No limit check yet.</p>;
  const at = checkedAt(debate, c);
  return (
    <>
      <p className="text-meta text-muted">
        Each limit {at !== null ? <>at <span className="num">{formatFrac(at)}</span>, </> : ""}from the check on {stageLabel(c)}
        {!c.passed && c.stage !== "decision" ? <>, which cut the size to <span className="num">{formatFrac(c.max_size)}</span></> : null}; mandate version <span className="num">{c.mandate_version}</span>. The mark is the limit; limits are code, and no agent can change them.
      </p>
      <ul className="mt-2 divide-y divide-line">
        {gauges(c).map((g) => (
          <li key={g.limit} data-limit={g.limit} className="py-2">
            <p className="flex items-baseline gap-2 text-label">
              <Icon name={g.passed ? "check" : "warning"} className={g.passed ? "text-muted" : "text-neg"} />
              <span className="font-semibold text-ink">{LIMIT_NAME[g.limit] ?? g.limit.replaceAll("_", " ")}</span>
            </p>
            <p className="mt-0.5 pl-6 text-meta text-ink-soft">{g.sentence}</p>
            {g.fill !== null && g.mark !== null && (
              <div aria-hidden className="relative mt-1.5 ml-6 h-1.5 rounded-full bg-line">
                <div className={`h-1.5 rounded-full ${g.passed ? "bg-up" : "bg-caution"}`} style={{ width: `${g.fill * 100}%` }} />
                <span className="absolute -top-1 h-3.5 w-0.5 -translate-x-px bg-ink" style={{ left: `${g.mark * 100}%` }} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

const edgarHref = (cik: string, a: string) => sourceHref(`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${a.replaceAll("-", "")}/${a}-index.htm`);

/** What the agents read: the research report and the filings behind it. */
function Sources({ debate, report }: { debate: Debate; report: Report | null }) {
  const id = debate.proposal.report_id;
  if (!id) return <p className="text-label text-muted">This debate names no research report.</p>;
  return (
    <div className="space-y-2 text-label">
      <p className="text-ink">
        Research report <Id>{id.slice(0, 8)}</Id>
        {report && (
          <span className="text-ink-soft">
            , {report.mode === "plain" ? "plain" : "written"}, <DateText iso={report.created_at}>{formatDateEt(report.created_at)}</DateText>
          </span>
        )}
      </p>
      {report && (
        <p className="text-meta text-muted">
          {formatCount(report.claims.length)} claims on build <Id>{report.build_id}</Id>
          {report.accessions.length > 0 ? `, from ${report.accessions.length} ${report.accessions.length === 1 ? "filing" : "filings"}:` : "; synthetic data has no filings."}
        </p>
      )}
      {report && report.accessions.length > 0 && (
        <ul className="space-y-0.5 text-meta">
          {report.accessions.map((a) => {
            const href = edgarHref(report.cik, a);
            return (
              <li key={a}>
                {href ? (
                  <a href={href} target="_blank" rel="noreferrer" className="text-brand underline underline-offset-2">
                    <Id>{a}</Id>
                  </a>
                ) : (
                  <Id>{a}</Id>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p>
        <Link href={`/research/${encodeURIComponent(debate.ticker)}`} className="text-brand underline underline-offset-2">
          {debate.ticker} research
        </Link>
        {" · "}
        <Link href={`/screener/${encodeURIComponent(debate.ticker)}`} className="text-brand underline underline-offset-2">
          {debate.ticker} detail
        </Link>
      </p>
    </div>
  );
}

/** The run in what the record holds. The record keeps no cost per debate, so none is shown. */
function Run({ debate }: { debate: Debate }) {
  const r = runFacts(debate);
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-label">
      <dt className="text-muted">Opened</dt>
      <dd className="text-ink-soft">
        <DateText iso={debate.created_at}>{formatDateTimeEt(debate.created_at)}</DateText>
      </dd>
      <dt className="text-muted">Turns</dt>
      <dd className="num text-ink-soft">
        {r.turns}, by {AGENT_NAME}
      </dd>
      <dt className="text-muted">Checks</dt>
      <dd className="num text-ink-soft">{r.checks}</dd>
      {r.seconds !== null && (
        <>
          <dt className="text-muted">Took</dt>
          <dd className="num text-ink-soft">{r.seconds} s</dd>
        </>
      )}
    </dl>
  );
}

export function SidePanel({ debate, report }: { debate: Debate; report: Report | null }) {
  return (
    <div className="space-y-5">
      <Block title="Plan">
        <Plan debate={debate} />
      </Block>
      <Block title="Mandate after this trade">
        <Mandate debate={debate} />
      </Block>
      <Block title="Sources">
        <Sources debate={debate} report={report} />
      </Block>
      <Block title="Run">
        <Run debate={debate} />
      </Block>
    </div>
  );
}
