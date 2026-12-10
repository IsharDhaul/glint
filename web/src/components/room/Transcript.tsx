"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { type ReactNode, useId } from "react";
import { Icon } from "@/components/ui/Icon";
import { useReducedMotion } from "@/components/ui/motion";
import { DateText, Id } from "@/components/ui/Type";
import { sourceHref } from "@/lib/company";
import { formatDateTimeEt, formatFrac } from "@/lib/format";
import { claimLabel, claimSource, isAssumption } from "@/lib/research";
import { type Check, type Debate, parseTrigger, type Role, ROLE_LABEL, stageLabel, triggerText, type Turn, turnHeadline, turnView } from "@/lib/room";
import { TurnFields } from "@/components/nebula/ThesisFields";
import { AGENT_NAME, type Figure, receipt, type Report, timeEt, type ToolRow, toolRows, turnTitle } from "./session";

export type Names = ReadonlyMap<string, { name: string; tier?: string }>;

const MARK: Record<Role, string> = { analyst: "text-agent-analyst", risk: "text-agent-risk", pm: "text-agent-pm" };

// A turn arrives whole and fades in over `base` on the `enter` curve (MOTION.md §2; WT-58 moves
// these into lib/motion/tokens.ts). Reduced motion shows it at once.
const ENTER = { duration: 0.24, ease: [0.05, 0.7, 0.1, 1] as const };

/** A step of the transcript: fades in as it arrives (inside AnimatePresence initial={false}, so
 * never on first paint). It leaves at once: a replay restarting is not an exit to watch. */
export function Arrive({ children }: { children: ReactNode }) {
  const still = useReducedMotion();
  return (
    <motion.li initial={still ? false : { opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0 } }} transition={ENTER}>
      {children}
    </motion.li>
  );
}

const edgarHref = (cik: string, accession: string) => sourceHref(`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${accession.replaceAll("-", "")}/${accession}-index.htm`);

/** One figure, down to where it came from: the filing's accession on EDGAR, a price, or the build. */
function FigureRow({ f, cik, names }: { f: Figure; cik: string; names: Names }) {
  const c = f.claim;
  const href = c.accession ? edgarHref(cik, c.accession) : null;
  return (
    <li data-claim={c.key} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-1.5">
      <span className="text-label text-ink-soft">
        {claimLabel(c, names)}
        {isAssumption(c) && <span className="ml-2 text-meta text-caution">a choice, not a fact</span>}
      </span>
      <span className="num text-label font-semibold text-ink">{f.text}</span>
      <span className="col-span-2 text-meta text-muted">
        {claimSource(c, names)}
        {c.accession && (
          <>
            {", accession "}
            {href ? (
              <a href={href} target="_blank" rel="noreferrer" className="text-brand underline underline-offset-2">
                <Id>{c.accession}</Id>
              </a>
            ) : (
              <Id>{c.accession}</Id>
            )}
          </>
        )}
        {!c.accession && c.source_kind === "price" && ", a market price (tier 2), not a filing"}
        {!c.accession && c.source_kind === "valuation" && ", computed by Glint from filed figures and the price"}
      </span>
    </li>
  );
}

/** One thing an agent did, collapsed to a line; opening it shows the inputs (brief step 3). */
function ToolRowView({ row, open, onToggle, cik, names, rowKey }: { row: ToolRow; open: boolean; onToggle: () => void; cik: string; names: Names; rowKey: string }) {
  const id = useId();
  const bad = row.kind === "grounding" && !row.grounded;
  return (
    <div data-tool={row.kind} data-row={rowKey} className="border-t border-line first:border-t-0">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={onToggle}
        className="flex w-full items-center gap-2 py-1.5 text-left text-label text-ink-soft hover:text-ink">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="shrink-0 text-muted" />
        {row.kind === "grounding" && <Icon name={row.grounded ? "check" : "warning"} className={bad ? "text-neg" : "text-muted"} />}
        <span className={bad ? "font-semibold text-ink" : ""}>{row.label}</span>
      </button>
      <div id={id} hidden={!open} className="pb-3 pl-6">
        <p className="text-meta text-muted">{row.detail}</p>
        {(row.kind === "read" || row.kind === "figures") && row.figures.length > 0 && (
          <ul aria-label={row.label} className="mt-1 divide-y divide-line">
            {row.figures.map((f) => (
              <FigureRow key={f.claim.id} f={f} cik={cik} names={names} />
            ))}
          </ul>
        )}
        {row.kind === "figures" && row.unmatched.length > 0 && (
          <p className="mt-2 text-meta text-muted">
            From its other inputs: <span className="num text-ink-soft">{row.unmatched.join(", ")}</span>
          </p>
        )}
        {row.kind === "choices" && (
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-label text-ink-soft">
            {row.items.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** One agent's turn as a message: its mark and name, the time, the text at reading size, its tool rows. */
export function TurnMessage({ turn, nth, debate, report, names, isOpen, toggle }: { turn: Turn; nth: number; debate: Debate; report: Report | null; names: Names; isOpen: (k: string) => boolean; toggle: (k: string) => void }) {
  const headId = useId();
  const v = turnView(turn);
  const withheld = turn.withheld || !turn.output;
  const rows = toolRows(turn, debate, report);
  return (
    <article aria-labelledby={headId} data-turn={turn.agent} className="rounded-panel px-1 py-2 outline-none focus-visible:ring-2 focus-visible:ring-hand" tabIndex={-1} data-step>
      <header className="flex flex-wrap items-baseline gap-x-2.5">
        <Icon name="spark" weight={600} className={`translate-y-0.5 text-section ${MARK[turn.agent]}`} />
        <span className="text-prose font-semibold text-ink">{turnTitle(turn, nth, debate.kind)}</span>
        <span className="text-meta text-muted">{AGENT_NAME}</span>
        <span className="ml-auto text-meta text-muted">
          <DateText iso={turn.created_at}>{timeEt(turn.created_at)}</DateText>
        </span>
      </header>
      <div className="mt-1.5 pl-7">
        <h3 id={headId} className="text-section font-semibold text-ink">
          {turnHeadline(turn, nth, debate.kind)}
        </h3>
        {withheld ? (
          <p className="mt-1.5 text-report text-ink-soft">A figure in this turn could not be traced to its inputs, twice, so its text is withheld and the debate stops here. Nothing it said reached a decision.</p>
        ) : (
          <div className="mt-1.5 space-y-3">
            {v.prose && <p className="text-report text-ink-soft">{v.prose}</p>}
            {v.variantView && (
              <div>
                <p className="text-label font-semibold text-ink">Where it differs from the market</p>
                <p className="mt-0.5 text-report text-ink-soft">{v.variantView}</p>
              </div>
            )}
            {v.concerns.length > 0 && (
              <div>
                <p className="text-label font-semibold text-ink">Concerns</p>
                <ul className="mt-0.5 list-disc space-y-1.5 pl-5 text-report text-ink-soft">
                  {v.concerns.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
        {/* Its estimates, kill criteria, unknowns, cited evidence and any no action (WT-69). */}
        <TurnFields turn={turn} debate={debate} />
        <div aria-label={`What the ${ROLE_LABEL[turn.agent].toLowerCase()} did`} role="group" className="mt-3 rounded-panel bg-well/70 px-3 py-0.5 ring-1 ring-line">
          {rows.map((r) => {
            const k = `t${turn.order}-${r.kind}`;
            return <ToolRowView key={k} rowKey={k} row={r} open={isOpen(k)} onToggle={() => toggle(k)} cik={debate.proposal.cik} names={names} />;
          })}
        </div>
      </div>
    </article>
  );
}

const STAGE_TITLE: Record<Check["stage"], string> = { proposal: "Mandate check", revision: "Mandate check", decision: "Limit check at decision time" };

/** The gate between turns, full width in the flow: code checks the mandate (principle 11). */
export function CheckRow({ check, isOpen, toggle }: { check: Check; isOpen: (k: string) => boolean; toggle: (k: string) => void }) {
  const id = useId();
  const k = `c-${check.stage}`;
  const failed = check.results.filter((r) => !r.passed);
  const open = isOpen(k);
  return (
    <div data-check={check.stage} data-step tabIndex={-1} className="rounded-panel bg-well px-4 py-2.5 ring-1 ring-line outline-none focus-visible:ring-2 focus-visible:ring-hand">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-label text-ink">
        <span aria-hidden className={`mr-1 size-2 rotate-45 ${check.passed ? "bg-up" : "bg-caution"}`} />
        <span>
          <span className="font-semibold">
            {STAGE_TITLE[check.stage]} on {stageLabel(check)}:
          </span>{" "}
          {check.passed ? "every limit passes." : check.max_size > 0 ? `${failed.length === 1 ? "one limit fails" : `${failed.length} limits fail`}, so the size is cut.` : "no size passes, so the debate stops."}
        </span>
        <span className="text-ink-soft">
          Largest size every limit allows: <span className="num text-ink">{formatFrac(check.max_size)}</span>.
        </span>
      </p>
      {failed.length > 0 && <p className="mt-1 text-label text-caution">{failed.map((r) => r.sentence).join(" ")}</p>}
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => toggle(k)} className="mt-1 inline-flex items-center gap-1.5 text-meta text-ink-soft hover:text-ink" data-row={k}>
        <Icon name={open ? "chevron-down" : "chevron-right"} className="text-muted" />
        The {check.results.length} limits, mandate version <span className="num">{check.mandate_version}</span>
      </button>
      <ul id={id} hidden={!open} className="mt-1.5 space-y-1 pl-5 text-meta text-ink-soft">
        {check.results.map((r) => (
          <li key={r.limit} className="flex items-baseline gap-2">
            <Icon name={r.passed ? "check" : "warning"} className={r.passed ? "text-muted" : "text-neg"} />
            <span className={r.passed ? "" : "font-semibold text-ink"}>
              {r.passed ? "" : "Fails: "}
              {r.sentence}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Your decision, joined to the transcript as the last message, with where it is recorded. */
export function Receipt({ debate }: { debate: Debate }) {
  const d = debate.decision;
  const text = receipt(debate);
  if (!d || !text) return null;
  return (
    <section aria-label="The decision" data-step tabIndex={-1} id="receipt" className="rounded-panel bg-raised px-4 py-3.5 ring-1 ring-line-strong outline-none focus-visible:ring-2 focus-visible:ring-hand">
      <header className="flex flex-wrap items-baseline gap-x-2.5">
        <span className="text-prose font-semibold text-ink">{d.mode === "human" ? "You" : "Portfolio manager, inside the mandate"}</span>
        <span className="ml-auto text-meta text-muted">
          <DateText iso={d.created_at}>{formatDateTimeEt(d.created_at)}</DateText>
        </span>
      </header>
      <h3 className="mt-1 text-section font-semibold text-ink">{text}</h3>
      <p className="mt-1 text-label text-ink-soft">
        {d.outcome === "reject"
          ? null
          : `${d.outcome === "resize" ? "The limit check at decision time cut the size you chose. On paper. " : "On paper. "}It fills at the close of the first trading session after the decision, never at an earlier close. `}
        The decision and every turn above are in the fund&apos;s ledger, which can&apos;t be edited:{" "}
        <Link href="/fund" className="text-brand underline underline-offset-2">
          see the ledger
        </Link>
        .
      </p>
      {d.reason && <p className="mt-1.5 text-label text-ink">Reason: {d.reason}</p>}
      {d.exit_triggers.length > 0 && (
        <ul className="mt-1.5 flex flex-wrap gap-x-6 gap-y-1 text-meta text-ink-soft">
          {d.exit_triggers.map((t) => (
            <li key={t}>{triggerText(parseTrigger(t))}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
