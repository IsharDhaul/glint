"use client";

import { useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { DateText } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { formatDateEt } from "@/lib/format";
import { useNextReviews } from "./api";
import { nextReviewFor, nextReviewReason, nextReviewTitle, notListed, sentence } from "./nextReviewWords";
import { triggerTitle } from "./words";

/**
 * A holding's next review, as the engine judges it: the date and the reason in words; due now
 * names what fires, in code's words; no date shows the engine's reason. Shown in the holding's
 * thesis panel on /fund and under "Why this review" in the room. Nothing while it loads.
 */
export function NextReviewBlock({ ticker }: { ticker: string }) {
  const q = useNextReviews();
  if (q.error) {
    const none = q.error instanceof ApiError && q.error.status === 404;
    return (
      <div data-next-review={ticker} className="space-y-1 text-label text-ink-soft">
        <p className="font-semibold text-ink">Next review</p>
        <p>{none ? "No fund yet, so no review is due." : "The next review couldn't be read just now."}</p>
      </div>
    );
  }
  if (!q.data) return null;
  const { session } = q.data;
  const r = nextReviewFor(q.data, ticker);
  const notes = [...(r?.notes ?? []), ...(q.data.notes ?? [])];
  return (
    <div data-next-review={ticker} data-status={r?.status ?? "not_listed"} className="space-y-1.5 text-label text-ink-soft">
      <p className="text-ink">
        <span className="font-semibold">Next review:</span>{" "}
        {r?.status === "scheduled" && r.due_from ? (
          <>
            on or after <DateText iso={r.due_from}>{formatDateEt(r.due_from)}</DateText>
          </>
        ) : r ? (
          lowerFirst(nextReviewTitle(r))
        ) : (
          "no date"
        )}
      </p>
      <p>{r ? nextReviewReason(r, session) : notListed(ticker, session)}</p>
      {r?.status === "due_now" && (r.triggers ?? []).length > 0 && (
        <ul className="space-y-1">
          {r.triggers!.map((t, i) => (
            <li key={`${t.kind}-${i}`} data-next-trigger={t.kind}>
              <span className="text-ink">{triggerTitle(t.kind)}.</span> {t.detail}
            </li>
          ))}
        </ul>
      )}
      {notes.length > 0 && (
        <ul role="note" aria-label="Not checked" className="space-y-1 text-meta text-muted">
          {notes.map((n) => (
            <li key={n}>Not checked: {sentence(n)}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

const lowerFirst = (s: string) => (s ? s[0]!.toLowerCase() + s.slice(1) : s);

/**
 * A holding no debate states a thesis on still has a next review: a fold of its own under the row,
 * "Next review of SYN0003", holding only that.
 */
export function NextReviewFold({ ticker }: { ticker: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div data-next-review-fold={ticker} className="order-last col-span-full">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)} className="flex items-center gap-1.5 py-1 text-label text-ink-soft hover:text-ink">
        <Icon name={open ? "chevron-down" : "chevron-right"} className="text-muted" />
        Next review of {ticker}
      </button>
      <div id={id} hidden={!open} className="mt-1 rounded-control bg-well px-4 py-3 ring-1 ring-line">
        <NextReviewBlock ticker={ticker} />
      </div>
    </div>
  );
}
