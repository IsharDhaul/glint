"use client";

import Link from "next/link";
import { type ReactNode, useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { DateText } from "@/components/ui/Type";
import { useDebates } from "@/lib/api/hooks";
import { formatDateEt } from "@/lib/format";
import { type Debate, STATUS_LABEL } from "@/lib/room";
import { useDebateBodies } from "./api";
import { debatesOn, isHold, latestThesis, noActionTurn, THESIS_DEPTH } from "./thesis";
import { EstimateBlock, KeyUnknowns, KillCriteria } from "./ThesisFields";
import { reasonShort } from "./words";

/** "the review of 3 Dec", linked to it in the agent room. */
function From({ debate }: { debate: Debate }) {
  return (
    <span className="text-meta text-muted">
      From{" "}
      <Link href={`/fund/room/${debate.id}`} className="text-brand underline underline-offset-2">
        the {debate.kind === "review" ? "review" : "debate"} of <DateText iso={debate.created_at}>{formatDateEt(debate.created_at)}</DateText>
      </Link>
    </span>
  );
}

function Part({ debate, children }: { debate: Debate; children: ReactNode }) {
  return (
    <div className="space-y-1">
      {children}
      <From debate={debate} />
    </div>
  );
}

/** How the newest review ended, in words. */
function reviewEnd(d: Debate): string {
  if (isHold(d)) {
    const na = noActionTurn(d)?.no_action;
    return na ? `held, ${reasonShort(na.reason)}` : "held";
  }
  return STATUS_LABEL[d.status].toLowerCase();
}

/**
 * A holding's latest thesis, opened from its row on the fund page (WT-69 step 2): the chance it
 * plays out and its range as Nebula's estimates, what would end it, what it doesn't know, and the
 * last review. Each part names the debate it came from. The next review is not shown: no API
 * returns it yet. Absent when no debate on the name states a thesis.
 */
export function HoldingThesis({ ticker }: { ticker: string }) {
  const list = useDebates();
  const on = debatesOn(ticker, list.data?.debates ?? []).slice(0, THESIS_DEPTH);
  const bodies = useDebateBodies(
    on.map((d) => d.id),
    on.length > 0,
  );
  const [open, setOpen] = useState(false);
  const id = useId();
  const read = bodies.every((b) => b.data || b.error);
  const debates = bodies.map((b) => b.data?.debate).filter((d): d is Debate => d !== undefined);
  const thesis = read && debates.length > 0 ? latestThesis(debates) : null;
  if (!thesis) return null;
  return (
    <div data-thesis={ticker} className="order-last col-span-full">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 py-1 text-label text-ink-soft hover:text-ink">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="text-muted" />
        Nebula&apos;s thesis on {ticker}
      </button>
      <div id={id} hidden={!open} className="mt-1 space-y-4 rounded-control bg-well px-4 py-3 ring-1 ring-line">
        {thesis.estimate && (
          <Part debate={thesis.estimate.debate}>
            <EstimateBlock p={thesis.estimate.value.p} upside={thesis.estimate.value.upside} downside={thesis.estimate.value.downside} />
          </Part>
        )}
        {thesis.kill && (
          <Part debate={thesis.kill.debate}>
            <KillCriteria items={thesis.kill.value} />
          </Part>
        )}
        {thesis.unknowns && (
          <Part debate={thesis.unknowns.debate}>
            <KeyUnknowns items={thesis.unknowns.value} />
          </Part>
        )}
        {(() => {
          const na = noActionTurn(thesis.latest)?.no_action;
          return na && !isHold(thesis.latest) ? (
            <p className="text-label text-ink-soft">
              Nebula&apos;s latest debate on {ticker} ended with no action: {reasonShort(na.reason)}.
            </p>
          ) : null;
        })()}
        {thesis.review && (
          <p data-last-review className="text-label text-ink-soft">
            Last reviewed <DateText iso={thesis.review.created_at}>{formatDateEt(thesis.review.created_at)}</DateText>: {reviewEnd(thesis.review)}.{" "}
            <Link href={`/fund/room/${thesis.review.id}`} className="text-brand underline underline-offset-2">
              Open the review
            </Link>
          </p>
        )}
      </div>
    </div>
  );
}
