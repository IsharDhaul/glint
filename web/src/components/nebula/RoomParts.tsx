"use client";

import { type ReactNode, useEffect, useId, useState } from "react";
import { flushSync } from "react-dom";
import { Icon } from "@/components/ui/Icon";
import type { Debate } from "@/lib/room";
import { useDebateBodies } from "./api";
import { NextReviewBlock } from "./NextReview";
import { isHold, noActionTurn, type Summary } from "./thesis";
import { reasonShort, triggerTitle } from "./words";

/**
 * A debate's line in the room's list (WT-69 step 3): a hold reads "Held · no new evidence", a
 * debate that ended with no action "No action · conflicting filings", any other review "Review ·"
 * and its status. `fallback` is the list's own status word.
 */
export function listLine(s: Summary, body: Debate | undefined, fallback: string): string {
  const na = body ? noActionTurn(body)?.no_action : null;
  const why = na ? ` · ${reasonShort(na.reason)}` : "";
  if (isHold(s)) return `Held${why}`;
  if (s.status === "no_action") return `No action${why}`;
  if (s.kind === "review") return `Review · ${fallback}`;
  return fallback;
}

/** How many no-action debates the list reads for their reason: the newest ones. Older rows say "Held" or "No action" alone. */
export const REASONS_READ = 12;

/** The list's lines, reading the newest no-action debates once each (cached under the room's own key) for their reason. */
export function useListLines(debates: readonly Summary[] | undefined): (s: Summary, fallback: string) => string {
  const ended = [...(debates ?? [])]
    .filter((d) => d.status === "no_action")
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, REASONS_READ);
  const bodies = useDebateBodies(ended.map((d) => d.id));
  const byId = new Map(bodies.flatMap((b) => (b.data ? [[b.data.debate.id, b.data.debate] as const] : [])));
  return (s, fallback) => listLine(s, byId.get(s.id), fallback);
}

/** Why a holding was due for review, in code's words (WT-66), and when the holding is next reviewed, as the engine judges it now. */
export function ReviewTriggers({ debate }: { debate: Debate }) {
  if (debate.kind !== "review" || !debate.triggers || debate.triggers.length === 0) return null;
  return (
    <section aria-label="Why this review" data-triggers className="mt-5 rounded-panel bg-well px-4 py-3 ring-1 ring-line">
      <h2 className="text-label font-semibold text-ink">Why this review</h2>
      <ul className="mt-1.5 space-y-1 text-label text-ink-soft">
        {debate.triggers.map((t, i) => (
          <li key={`${t.kind}-${i}`} data-trigger={t.kind}>
            <span className="text-ink">{triggerTitle(t.kind)}.</span> {t.detail}
          </li>
        ))}
      </ul>
      <div className="mt-3 border-t border-line pt-3">
        <NextReviewBlock ticker={debate.ticker} />
      </div>
    </section>
  );
}

/**
 * A hold in the transcript: one compact row, "Held ADBE · no new evidence", that opens to the
 * analyst's turn. Anything other than a hold shows its transcript as it is.
 */
export function HoldFold({ debate, children }: { debate: Debate; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const hold = isHold(debate);
  // The room's keys (j, k, e) act on the transcript's steps. While the hold is closed they open it
  // first, in the capture phase and synchronously, so the room's own handler then finds the turn.
  useEffect(() => {
    if (!hold || open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || !["j", "k", "e"].includes(e.key)) return;
      const t = e.target;
      if (t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName) || t.getAttribute("role") === "slider")) return;
      if (document.querySelector('[role="dialog"]')) return;
      flushSync(() => setOpen(true));
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [hold, open]);
  if (!hold) return <>{children}</>;
  const na = noActionTurn(debate)?.no_action;
  return (
    <div data-hold={debate.id} className="mt-6">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2.5 rounded-panel bg-raised px-4 py-3 text-left ring-1 ring-line-strong hover:ring-ink-soft">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="shrink-0 text-muted" />
        <span className="text-prose font-semibold text-ink">Held {debate.ticker}</span>
        {na && <span className="text-label text-ink-soft">· {reasonShort(na.reason)}</span>}
        <span className="ml-auto text-meta text-muted">{open ? "Hide the turn" : "Open the turn"}</span>
      </button>
      <div id={id} hidden={!open}>
        {children}
      </div>
    </div>
  );
}
