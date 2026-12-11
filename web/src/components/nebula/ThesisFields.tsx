"use client";

import type { ReactNode } from "react";
import { Id } from "@/components/ui/Type";
import type { components } from "@/lib/api/types";
import { sourceHref } from "@/lib/company";
import { formatCount, formatFrac } from "@/lib/format";
import { type Debate, parseTrigger, triggerText, type Turn } from "@/lib/room";
import { uncheckedRevision } from "./thesis";
import { evidenceRef, reasonLong } from "./words";

type S = components["schemas"];

/** The label every estimate carries, wherever it appears (principle 10). */
export const ESTIMATE_LABEL = "Nebula's estimate";

/** A figure the agent chose, with its label beside it in words. */
export function EstimateTag({ plural = false }: { plural?: boolean }) {
  return (
    <span data-estimate className="ml-2 inline-block rounded-full px-2 py-px text-meta text-caution ring-1 ring-caution/40">
      {plural ? "Nebula's estimates" : ESTIMATE_LABEL}
    </span>
  );
}

function Block({ title, children, label }: { title: string; children: ReactNode; label?: string }) {
  return (
    <div role="group" aria-label={label ?? title}>
      <p className="text-label font-semibold text-ink">{title}</p>
      <div className="mt-1">{children}</div>
    </div>
  );
}

/** What a revision's probability says beside it: the threshold wasn't compared with it. */
export const FIRST_PROPOSAL_ONLY = "the threshold applies to the first proposal";

/**
 * The probability and the range, each labelled as Nebula's estimate. `revised`: a revision's
 * probability, which code did not compare with the threshold (`uncheckedRevision`); it says so.
 */
export function EstimateBlock({ p, upside, downside, revised = false }: { p: number; upside: number | null; downside: number | null; revised?: boolean }) {
  return (
    <Block title="How likely, and how far" label="Nebula's estimates">
      <ul className="space-y-1 text-label text-ink-soft">
        <li data-field="p_thesis">
          Chance the thesis plays out by the review: <span className="num font-semibold text-ink">{formatFrac(p)}</span>
          {" "}<EstimateTag />
        </li>
        {revised && (
          <li data-threshold="first-proposal" className="text-muted">
            Revised to <span className="num">{formatFrac(p)}</span>; {FIRST_PROPOSAL_ONLY} (<code className="font-code">abstain.min_p_thesis</code>), so code didn&apos;t compare this one with it.
          </li>
        )}
        {(upside !== null || downside !== null) && (
          <li data-field="range">
            Over the review horizon, good case <span className="num font-semibold text-ink">{upside !== null ? formatFrac(upside) : "—"}</span>, bad case{" "}
            <span className="num font-semibold text-ink">{downside !== null ? formatFrac(downside) : "—"}</span>
            {" "}<EstimateTag plural />
          </li>
        )}
      </ul>
    </Block>
  );
}

/** What would end the thesis: an exit trigger code checks, or a filing condition the next review reads. */
export function KillCriteria({ items }: { items: readonly S["KillCriterion"][] }) {
  return (
    <Block title="What would end it">
      <ul className="list-disc space-y-1 pl-5 text-label text-ink-soft">
        {items.map((k, i) => (
          <li key={i} data-kill={k.kind}>
            {k.kind === "exit_trigger" && k.trigger ? (
              <>
                {triggerText(parseTrigger(k.trigger))}. <span className="text-muted">Code checks it, if the decision keeps it.</span>
              </>
            ) : (
              <>
                {k.condition ?? "A filing condition with no words recorded."} <span className="text-muted">The next review reads it.</span>
              </>
            )}
          </li>
        ))}
      </ul>
    </Block>
  );
}

export function KeyUnknowns({ items }: { items: readonly S["KeyUnknown"][] }) {
  return (
    <Block title="What it doesn't know">
      <ul className="list-disc space-y-1 pl-5 text-label text-ink-soft">
        {items.map((u, i) => (
          <li key={i}>
            {u.question} <span className="text-muted">Settled by: {u.resolved_by}</span>
          </li>
        ))}
      </ul>
    </Block>
  );
}

const edgarHref = (cik: string, accession: string) => sourceHref(`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${accession.replaceAll("-", "")}/${accession}-index.htm`);

/** The evidence items a review's answer cites (WT-65 ids): each one's filing on EDGAR and its place in the document. */
export function CitedEvidence({ ids, cik }: { ids: readonly string[]; cik: string }) {
  if (ids.length === 0) return <p className="text-label text-ink-soft">It cites no filing evidence.</p>;
  return (
    <Block title={`Evidence it cites · ${formatCount(ids.length)} ${ids.length === 1 ? "item" : "items"}`} label="Evidence it cites">
      <ul className="space-y-1 text-meta text-ink-soft">
        {ids.map((id) => {
          const e = evidenceRef(id);
          const href = e.accession ? edgarHref(cik, e.accession) : null;
          return (
            <li key={id} data-evidence={id}>
              <span className="text-ink">{e.kind}</span>
              {e.accession ? (
                <>
                  {", accession "}
                  {href ? (
                    <a href={href} target="_blank" rel="noreferrer" className="text-brand underline underline-offset-2">
                      <Id>{e.accession}</Id>
                    </a>
                  ) : (
                    <Id>{e.accession}</Id>
                  )}
                </>
              ) : (
                <>
                  , <Id>{id}</Id>
                </>
              )}
              {e.document && (
                <>
                  , <Id>{e.document}</Id>
                </>
              )}
              {e.start !== null && e.end !== null && (
                <>
                  , characters <span className="num">{formatCount(e.start)}</span> to <span className="num">{formatCount(e.end)}</span>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </Block>
  );
}

/** Why the turn ended its debate with no action: the reason in words, and whether code forced it. */
export function NoActionBlock({ turn, debate }: { turn: Turn; debate: Debate }) {
  const na = turn.no_action;
  if (!na) return null;
  const review = debate.kind === "review";
  const why = review && na.reason === "NO_NEW_EVIDENCE" ? "nothing is new since the last review" : reasonLong(na.reason);
  const lead = review ? "Held" : "No action";
  return (
    <div data-no-action={na.reason} data-forced={na.forced} className="rounded-panel bg-raised px-3 py-2.5 ring-1 ring-line-strong">
      <p className="text-label text-ink">
        <span className="font-semibold">{lead}:</span> {why}.
      </p>
      {na.forced ? (
        <p className="mt-1 text-label text-ink-soft">
          {na.reason === "LOW_PROBABILITY" && na.min_p_thesis != null && turn.p_thesis != null ? (
            <>
              Code turned the analyst&apos;s answer into no action: its chance the thesis plays out, <span className="num text-ink">{formatFrac(turn.p_thesis)}</span> ({ESTIMATE_LABEL}), is below the fund&apos;s
              threshold of <span className="num text-ink">{formatFrac(na.min_p_thesis)}</span> (<code className="font-code">abstain.min_p_thesis</code> in the config). Its answer is kept above.
            </>
          ) : (
            <>Code turned the analyst&apos;s answer into {review ? "a hold" : "no action"}{na.explanation ? `: ${na.explanation}` : "."}</>
          )}
        </p>
      ) : (
        na.explanation && (
          <p className="mt-1 text-report text-ink-soft">
            <span className="sr-only">In the analyst&apos;s words: </span>
            {na.explanation}
          </p>
        )
      )}
    </div>
  );
}

const str = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);

/**
 * What WT-64 and WT-66 added to an analyst's turn, under its prose: the review's own words (what's
 * new, the case against), the probability and range as Nebula's estimates, the kill criteria and
 * key unknowns, the evidence a review cites, and why it ended with no action. Each part shows only
 * when the turn has it; a turn stored before WT-64 shows none.
 */
export function TurnFields({ turn, debate }: { turn: Turn; debate: Debate }) {
  if (turn.agent !== "analyst" || turn.withheld || !turn.output) return null;
  const o = turn.output;
  const whatsNew = debate.kind === "review" ? str(o.whats_new) : null;
  const against = debate.kind === "review" ? str(o.case_against) : null;
  const parts = [
    whatsNew && (
      <Block key="new" title="What's new since the last look">
        <p className="text-report text-ink-soft">{whatsNew}</p>
      </Block>
    ),
    against && (
      <Block key="against" title="The case against">
        <p className="text-report text-ink-soft">{against}</p>
      </Block>
    ),
    turn.p_thesis != null && <EstimateBlock key="est" p={turn.p_thesis} upside={turn.upside ?? null} downside={turn.downside ?? null} revised={uncheckedRevision(turn, debate)} />,
    turn.kill_criteria && turn.kill_criteria.length > 0 && <KillCriteria key="kill" items={turn.kill_criteria} />,
    turn.key_unknowns && turn.key_unknowns.length > 0 && <KeyUnknowns key="unk" items={turn.key_unknowns} />,
    turn.cited_evidence != null && <CitedEvidence key="ev" ids={turn.cited_evidence} cik={debate.proposal.cik} />,
    turn.no_action && <NoActionBlock key="na" turn={turn} debate={debate} />,
  ].filter(Boolean);
  if (parts.length === 0) return null;
  return (
    <div data-turn-fields className="mt-3 space-y-3">
      {parts}
    </div>
  );
}
