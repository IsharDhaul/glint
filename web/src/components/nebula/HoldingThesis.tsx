"use client";

import Link from "next/link";
import { type ReactNode, useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { Provenance } from "@/components/ui/Provenance";
import { DateText } from "@/components/ui/Type";
import { useDebates } from "@/lib/api/hooks";
import { formatDateEt } from "@/lib/format";
import { type Debate, STATUS_LABEL } from "@/lib/room";
import { useDebateBodies } from "./api";
import { debatesOn, isHold, latestThesis, noActionTurn, THESIS_DEPTH, uncheckedRevision } from "./thesis";
import { NextReviewBlock, NextReviewFold } from "./NextReview";
import { EstimateBlock, KeyUnknowns, KillCriteria } from "./ThesisFields";
import { reasonShort } from "./words";

/** How a debate ended, in words: "held, no new evidence", "ended with no action: conflicting filings". */
function ending(d: Debate): string {
  const na = noActionTurn(d)?.no_action;
  if (isHold(d)) return na ? `held, ${reasonShort(na.reason)}` : "held";
  if (d.status === "no_action") return na ? `ended with no action: ${reasonShort(na.reason)}` : "ended with no action";
  if (d.status === "decided" && d.decision) return d.decision.outcome === "reject" ? "rejected" : "approved";
  return STATUS_LABEL[d.status].toLowerCase();
}

/** "From the review of 3 Dec, held, no new evidence", linked to it in the agent room. */
function From({ debate }: { debate: Debate }) {
  return (
    <span className="text-meta text-muted">
      From{" "}
      <Link href={`/fund/room/${debate.id}`} className="text-brand underline underline-offset-2">
        the {debate.kind === "review" ? "review" : "debate"} of <DateText iso={debate.created_at}>{formatDateEt(debate.created_at)}</DateText>
      </Link>
      , {ending(debate)}.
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

/**
 * A holding's latest thesis, opened from its row on the fund page (WT-69 step 2): the chance it
 * plays out and its range as Nebula's estimates, what would end it, what it doesn't know, and the
 * last review. Each part names the debate it came from. The next review is the engine's
 * (`GET /api/fund/reviews/next`). A holding no debate states a thesis on gets a fold with its next
 * review alone.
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
  const unread = on.filter((_, i) => bodies[i]?.error);
  const thesis = read && debates.length > 0 ? latestThesis(debates) : null;
  if (!thesis) return (list.data || list.error) && read ? <NextReviewFold ticker={ticker} /> : null;
  const newest = debates[0]!;
  return (
    <div data-thesis={ticker} className="order-last col-span-full">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 py-1 text-label text-ink-soft hover:text-ink">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="text-muted" />
        Nebula&apos;s thesis on {ticker}
      </button>
      <div id={id} hidden={!open} className="mt-1 space-y-4 rounded-control bg-well px-4 py-3 ring-1 ring-line">
        <Provenance kind="illustrative" detail="the analyst's words and choices, written by a model; the probability and range are Nebula's estimates" />
        {thesis.estimate && (
          <Part debate={thesis.estimate.debate}>
            <EstimateBlock p={thesis.estimate.value.p} upside={thesis.estimate.value.upside} downside={thesis.estimate.value.downside} revised={uncheckedRevision(thesis.estimate.turn, thesis.estimate.debate)} />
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
        {newest.id !== thesis.latest.id && (
          <p data-newest className="text-label text-ink-soft">
            Newer than these: the {newest.kind === "review" ? "review" : "debate"} of <DateText iso={newest.created_at}>{formatDateEt(newest.created_at)}</DateText>, {ending(newest)}, which states no thesis.{" "}
            <Link href={`/fund/room/${newest.id}`} className="text-brand underline underline-offset-2">
              Open it
            </Link>
          </p>
        )}
        {unread.length > 0 && (
          <p role="note" className="text-label text-ink-soft">
            {unread.length === 1 ? "One debate" : `${unread.length} debates`} on {ticker} couldn&apos;t be read just now, so a newer thesis may be missing here.
          </p>
        )}
        {thesis.review && (
          <p data-last-review className="text-label text-ink-soft">
            Last reviewed <DateText iso={thesis.review.created_at}>{formatDateEt(thesis.review.created_at)}</DateText>: {ending(thesis.review)}.{" "}
            <Link href={`/fund/room/${thesis.review.id}`} className="text-brand underline underline-offset-2">
              Open the review
            </Link>
          </p>
        )}
        <NextReviewBlock ticker={ticker} />
      </div>
    </div>
  );
}
