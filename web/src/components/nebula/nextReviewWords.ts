// A holding's next review in words (fix/fund-next-review, after the next-review contract). The
// engine judges it (`GET /api/fund/reviews/next`, the same check as `glint fund review --dry-run`);
// this file only words what it sends. A date is shown only when the API gives one: a holding with
// no date shows the engine's reason instead, never a date worked out here.

import type { components } from "@/lib/api/types";
import { formatDateEt } from "@/lib/format";
import { triggerTitle } from "./words";

type S = components["schemas"];
export type NextReview = S["NextReview"];
export type NextReviews = S["NextReviewsResponse"];

/** An engine clause as a sentence: first letter up, one full stop. */
export function sentence(s: string): string {
  const t = s.trim();
  if (!t) return t;
  const up = t[0]!.toUpperCase() + t.slice(1);
  return /[.!?]$/.test(up) ? up : `${up}.`;
}

const lowerFirst = (s: string) => (s ? s[0]!.toLowerCase() + s.slice(1) : s);

/** "a and b", "a, b and c". */
function and(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/**
 * The headline: "Due now: new filings and a large price move" (naming what fires), "On or after
 * 2026-12-17", or "No date". A due-now row with no trigger named says "Due now" alone.
 */
export function nextReviewTitle(r: NextReview): string {
  if (r.status === "due_now") {
    const kinds = [...new Set((r.triggers ?? []).map((t) => t.kind))];
    return kinds.length > 0 ? `Due now: ${and(kinds.map((k) => lowerFirst(triggerTitle(k))))}` : "Due now";
  }
  if (r.status === "scheduled" && r.due_from) return `On or after ${formatDateEt(r.due_from)}`;
  return "No date";
}

/** The reason under the headline, in words. Unavailable: the engine's own sentence, never a guessed date. */
export function nextReviewReason(r: NextReview, session: string | null): string {
  if (r.status === "due_now") {
    const at = session ? ` (${formatDateEt(session)})` : "";
    return r.deferred
      ? `Due at this session${at}, but the session's limit on reviews is reached: it waits for the next session, triggered names and larger positions first.`
      : `Due at this session${at}, for the reasons below.`;
  }
  if (r.status === "scheduled" && r.due_from) {
    const last = r.last_look ? formatDateEt(r.last_look) : null;
    const since = last ? (r.reviewed === false ? `the decision that last traded it, on ${last} (it has no review yet)` : `its last review, on ${last}`) : null;
    const every = r.every_days != null && since ? `${r.every_days} days after ${since}. ` : "";
    return `${every}It runs at the first session on or after ${formatDateEt(r.due_from)}, sooner if a new filing, a large price move or a trigger coming near makes it due first.`;
  }
  if (r.note) return sentence(r.note.message);
  return "The review check gave no date and no reason.";
}

/** The row for a ticker, or null when the check doesn't list it (it lists holdings only). */
export function nextReviewFor(res: NextReviews | undefined, ticker: string): NextReview | null {
  return res?.reviews.find((r) => r.ticker === ticker) ?? null;
}

/** What a missing row means, in words. */
export function notListed(ticker: string, session: string | null): string {
  const at = session ? ` for ${formatDateEt(session)}` : "";
  return `The review check${at} doesn't list ${ticker}: it lists the fund's holdings only, so ${ticker} has no next review.`;
}
