"use client";

import { type ReactNode, useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import type { Debate } from "@/lib/room";
import { useDebateBodies } from "./api";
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

/** The list's lines, reading each no-action debate once (cached under the room's own key) for its reason. */
export function useListLines(debates: readonly Summary[] | undefined): (s: Summary, fallback: string) => string {
  const ended = (debates ?? []).filter((d) => d.status === "no_action");
  const bodies = useDebateBodies(ended.map((d) => d.id));
  const byId = new Map(bodies.flatMap((b) => (b.data ? [[b.data.debate.id, b.data.debate] as const] : [])));
  return (s, fallback) => listLine(s, byId.get(s.id), fallback);
}

/** Why a holding was due for review, in code's words (WT-66). */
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
  if (!isHold(debate)) return <>{children}</>;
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
