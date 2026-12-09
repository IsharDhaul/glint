"use client";

import Link from "next/link";
import { Fragment, type ReactNode, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { Table, Td, Th, Tr } from "@/components/ui/Table";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { Id } from "@/components/ui/Type";
import { eventLabel, eventSentence, type LedgerEvent } from "@/lib/fund";
import { formatCount, formatDate } from "@/lib/format";
import { checkSentence, decisionSentence, executionLines, exitTriggers, proposalSentence, reviewSentence, type Trail, trailOf, TRAIL_TYPES, turnLines } from "./trail";

type Show = "decisions" | "all";

/**
 * The fund's ledger (principle 12): append-only, hash-chained, newest first. One of the three
 * places a table is right (HANDOFF.md §5). Daily value records are most of the rows, so the
 * default view leaves them out; "Everything" shows them. A record that belongs to a trade opens
 * to show the trade's trail: who proposed it and why, what the limit checker said, who decided,
 * the orders and fills, and the outcome (principle 5, WT-55).
 */
export function Ledger({ events, verified }: { events: readonly LedgerEvent[]; verified: boolean }) {
  const [show, setShow] = useState<Show>("decisions");
  const [limit, setLimit] = useState(25);
  const [open, setOpen] = useState<ReadonlySet<number>>(new Set());
  const rows = [...events].reverse().filter((e) => show === "all" || e.event_type !== "nav");
  const shown = rows.slice(0, limit);
  const toggle = (seq: number) =>
    setOpen((s) => {
      const next = new Set(s);
      if (!next.delete(seq)) next.add(seq);
      return next;
    });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup
          label="Ledger rows"
          value={show}
          onChange={(v) => {
            setShow(v);
            setLimit(25);
          }}
          options={[
            { value: "decisions", label: "Orders and changes" },
            { value: "all", label: "Everything" },
          ]}
        />
        <p className="text-meta text-muted" role="status">
          {formatCount(shown.length)} of {formatCount(rows.length)} records, newest first.{" "}
          {verified ? "The hash chain verifies: no record has been changed." : <span className="font-semibold text-neg">The hash chain does not verify. Run glint fund replay.</span>}
        </p>
      </div>
      <div tabIndex={0} role="group" aria-label="Ledger records, scrollable" className="max-h-[32rem] overflow-auto rounded-panel bg-paper shadow-card ring-1 ring-line">
        <Table scroll={false} caption="Fund ledger, newest first. Trade records open to show the trade's trail.">
          <thead className="sticky top-0 z-10">
            <tr>
              <Th num>No.</Th>
              <Th>Session</Th>
              <Th>Record</Th>
              <Th>What happened</Th>
              <Th>Hash</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((e) => {
              const opens = TRAIL_TYPES.has(e.event_type);
              const isOpen = opens && open.has(e.seq);
              const panelId = `ledger-trail-${e.seq}`;
              return (
                <Fragment key={e.seq}>
                  <Tr data-seq={e.seq}>
                    <Td num className="num">
                      {formatCount(e.seq)}
                    </Td>
                    <Td className="num whitespace-nowrap">{e.session ? formatDate(e.session) : "—"}</Td>
                    <Td crisp className="whitespace-nowrap">
                      {opens ? (
                        <button
                          type="button"
                          aria-expanded={isOpen}
                          aria-controls={isOpen ? panelId : undefined}
                          aria-label={`${eventLabel(e)} ${formatCount(e.seq)}: ${isOpen ? "hide" : "show"} the trade's trail`}
                          onClick={() => toggle(e.seq)}
                          className="-ml-1 inline-flex items-center gap-1 rounded-control px-1 hover:text-ink"
                        >
                          <span aria-hidden className={`text-meta text-muted transition-transform duration-150 ${isOpen ? "rotate-90" : ""}`}>
                            <Icon name="chevron-right" />
                          </span>
                          {eventLabel(e)}
                        </button>
                      ) : (
                        eventLabel(e)
                      )}
                    </Td>
                    <Td className="min-w-64">{eventSentence(e)}</Td>
                    <Td>
                      <Id>{e.hash.slice(0, 10)}</Id>
                    </Td>
                  </Tr>
                  {isOpen && (
                    <tr id={panelId}>
                      <td colSpan={5} className="border-b border-line bg-dune px-cell py-3">
                        <TrailPanel trail={trailOf(e, events)!} ticker={typeof e.payload.ticker === "string" ? e.payload.ticker : null} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </Table>
      </div>
      {rows.length > shown.length && (
        <button type="button" onClick={() => setLimit((n) => n + 50)} className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft">
          Show 50 more
        </button>
      )}
    </div>
  );
}

function Step({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[9rem_minmax(0,1fr)]">
      <dt className="text-label font-medium text-ink">{title}</dt>
      <dd className="text-cell text-ink-soft">{children}</dd>
    </div>
  );
}

function Lines({ items }: { items: string[] }) {
  return items.length === 1 ? (
    <>{items[0]}</>
  ) : (
    <ul className="space-y-0.5">
      {items.map((s, i) => (
        <li key={i}>{s}</li>
      ))}
    </ul>
  );
}

/** A trade's trail, in the order it happened. Each line is what the ledger record states. */
function TrailPanel({ trail, ticker }: { trail: Trail; ticker: string | null }) {
  const t = trail;
  const turns = t.decision ? turnLines(t.decision) : [];
  const triggers = t.decision ? exitTriggers(t.decision) : [];
  const execution = executionLines(t);
  return (
    <section aria-label={`Trail of the ${ticker ?? "trade"} trade`} data-trail className="space-y-2">
      {t.proposalId === null && t.decision === null ? (
        <p className="text-cell text-ink-soft">Placed without a decision: no proposal, limit check or debate is linked to this order, so there is no reasoning to show. Only orders that come out of the agent room carry one.</p>
      ) : null}
      <dl className="space-y-2">
        {t.proposalId !== null && <Step title="Proposed">{t.proposal ? proposalSentence(t.proposal) : "The proposal record isn't in this ledger."}</Step>}
        {turns.length > 0 && (
          <Step title="The debate">
            <Lines items={turns} />
          </Step>
        )}
        {t.proposalId !== null && <Step title="Limit checks">{t.checks.length ? <Lines items={t.checks.map(checkSentence)} /> : "None recorded yet."}</Step>}
        {t.proposalId !== null && <Step title="Decision">{t.decision ? decisionSentence(t.decision) : "Not decided yet."}</Step>}
        {triggers.length > 0 && <Step title="Exit triggers">{triggers.join(", ")}</Step>}
        {execution.length > 0 && (
          <Step title="Orders and fills">
            <Lines items={execution} />
          </Step>
        )}
        {t.decision !== null && <Step title="Outcome">{t.reviews.length ? <Lines items={t.reviews.map(reviewSentence)} /> : "No outcome review is due yet."}</Step>}
      </dl>
      {t.proposalId !== null && (
        <Link href={`/fund/room/${encodeURIComponent(t.proposalId)}`} className="inline-flex items-center gap-1 text-label text-ink underline decoration-line-strong underline-offset-2 hover:decoration-ink">
          Read what each agent said, and what risk argued
          <Icon name="chevron-right" />
        </Link>
      )}
    </section>
  );
}
