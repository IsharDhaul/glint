"use client";

import { useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Slider } from "@/components/ui/Slider";
import { ApiError } from "@/lib/api/client";
import { useDecide } from "@/lib/api/hooks";
import { formatFrac } from "@/lib/format";
import type { Debate } from "@/lib/room";
import { decisionTerms, SIZE_STEP } from "./session";

type Asking = "approve" | "reject" | null;

/**
 * Your decision's state, owned by the page so the keys (`a`, `r`) and the bar act on the same
 * size and reason. `onDecided` runs once the engine has answered (a decision, or a block at the
 * decision-time check).
 */
export function useDecision(debate: Debate | undefined, onDecided: () => void) {
  const t = debate ? decisionTerms(debate) : null;
  const decide = useDecide(debate?.id ?? "");
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState<Asking>(null);
  // The size you picked, for these terms only: a new debate (or new terms) starts again at the
  // portfolio manager's size.
  const termsKey = `${debate?.id}:${t?.lo}:${t?.hi}:${t?.start}`;
  const [picked, setPicked] = useState<{ key: string; size: number } | null>(null);
  const size = picked?.key === termsKey ? picked.size : (t?.start ?? 0);
  const open = debate?.status === "awaiting_decision" && t !== null;
  const send = (outcome: "approve" | "reject") => {
    if (!open || decide.isPending) return;
    setAsking(null);
    decide.mutate({ outcome, size: outcome === "approve" ? size : null, reason: reason.trim() || null }, { onSuccess: onDecided });
  };
  const ready = open && !decide.isPending;
  return {
    open,
    terms: t,
    size,
    setSize: (v: number) => setPicked({ key: termsKey, size: v }),
    reason,
    setReason,
    pending: decide.isPending,
    error: decide.error instanceof ApiError ? decide.error.message : decide.error ? "The decision didn't go through. Nothing was ordered." : null,
    // Approving against the portfolio manager's rejection asks first, as a rejection always does.
    approve: () => ready && (t?.pmRejected ? setAsking("approve") : send("approve")),
    askReject: () => ready && setAsking("reject"),
    asking,
    setAsking,
    confirm: () => asking && send(asking),
  };
}

export type DecisionState = ReturnType<typeof useDecision>;

/**
 * Docked where a message box would sit (brief step 6): the size, inside the engine's range, an
 * optional reason (the only thing you type here), Reject, and one primary Approve. On a phone it
 * is one row until you open the size and reason, so it never covers the debate.
 */
export function DecisionDock({ s, onLeave }: { s: DecisionState; onLeave: () => void }) {
  const reasonId = useId();
  const optionsId = useId();
  const [more, setMore] = useState(false);
  if (!s.open || !s.terms) return null;
  const t = s.terms;
  const fixed = t.hi - t.lo < SIZE_STEP / 2;
  const up = t.checked > t.current;
  return (
    <section aria-label="Your decision" className="border-t border-line-strong bg-raised-sky px-4 py-3.5 backdrop-blur-md sm:px-6">
      {t.pmRejected && (
        <p className="mb-2 text-label text-caution">The portfolio manager rejected this trade. You can still approve it, inside the checked size; you will be asked first.</p>
      )}
      <div className="grid items-end gap-x-6 gap-y-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
        <div id={optionsId} className={more ? "" : "max-md:hidden"}>
          <div className="flex items-baseline justify-between gap-3 text-label">
            <span className="text-ink">Size, as a share of the fund</span>
            <span className="num font-semibold text-ink">{formatFrac(s.size)}</span>
          </div>
          {fixed ? (
            <p className="mt-1 text-meta text-muted">The only size that trades here.</p>
          ) : (
            <Slider label="Size, as a share of the fund" value={s.size} min={t.lo} max={t.hi} step={SIZE_STEP} onChange={s.setSize} valueText={formatFrac(s.size)} disabled={s.pending} className="mt-1" />
          )}
          <p className="mt-1 text-meta text-muted">
            {up ? `Up to ${formatFrac(t.checked)}, the checked size` : `Down to ${formatFrac(t.checked)}, the checked size`}
            {t.current > 0 ? `, from ${formatFrac(t.current)} now` : ""}.{t.pm !== null && <> The portfolio manager chose {formatFrac(t.pm)}.</>}
          </p>
        </div>
        <div className={more ? "" : "max-md:hidden"}>
          <label htmlFor={reasonId} className="text-label text-ink">
            Reason <span className="text-muted">(optional, kept in the ledger)</span>
          </label>
          <input
            id={reasonId}
            value={s.reason}
            onChange={(e) => s.setReason(e.target.value)}
            onKeyDown={(e) => {
              // Esc leaves the field and gives the keys back to the page (a, r, j, k).
              if (e.key === "Escape") {
                e.preventDefault();
                onLeave();
              }
            }}
            maxLength={280}
            disabled={s.pending}
            placeholder="Why you decided"
            className="mt-1 h-10 w-full rounded-control border border-line-strong bg-well px-3 text-label text-ink placeholder:text-muted"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="secondary" disabled={s.pending} onClick={s.askReject} aria-keyshortcuts="r">
            Reject
          </Button>
          <Button variant="primary" disabled={s.pending} onClick={s.approve} aria-keyshortcuts="a">
            {s.pending ? "Sending…" : `Approve ${formatFrac(s.size)}`}
          </Button>
          <button type="button" aria-expanded={more} aria-controls={optionsId} onClick={() => setMore((m) => !m)} className="inline-flex h-10 items-center px-1 text-label text-ink-soft underline underline-offset-2 md:hidden">
            {more ? "Hide size and reason" : "Size and reason"}
          </button>
        </div>
      </div>
      <p className="mt-2 text-meta text-muted">Limits are checked again when you decide. An approved order fills at the next close.</p>
      {s.error && (
        <p role="alert" className="mt-2 text-label font-semibold text-neg">
          {s.error}
        </p>
      )}
      <Dialog
        open={s.asking !== null}
        onOpenChange={(o) => !o && s.setAsking(null)}
        title={s.asking === "approve" ? `Approve ${formatFrac(s.size)} against the portfolio manager?` : "Reject this trade?"}
        description={s.asking === "approve" ? "The portfolio manager rejected it. The limits are checked again when you approve, and your reason goes into the ledger." : "Nothing will be ordered. The rejection and your reason go into the ledger."}>
        <div className="flex justify-end gap-2.5">
          <Button variant="secondary" onClick={() => s.setAsking(null)}>
            Keep it open
          </Button>
          <Button variant="primary" onClick={s.confirm}>
            {s.asking === "approve" ? `Approve ${formatFrac(s.size)}` : "Reject"}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}
