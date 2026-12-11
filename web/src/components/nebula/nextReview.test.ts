import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import type { Debate } from "@/lib/room";
import mock from "../../../mocks/fund_next_reviews.json";
import roomJson from "../../../mocks/room.json";
import { nextReviewsKey } from "./api";
import { HoldingThesis } from "./HoldingThesis";
import { NextReviewBlock } from "./NextReview";
import { type NextReview, nextReviewFor, nextReviewReason, nextReviewTitle, type NextReviews, notListed, sentence } from "./nextReviewWords";
import { renderWith, textOf } from "./render";
import { ReviewTriggers } from "./RoomParts";

const SESSION = "2026-12-11";
const row = (over: Partial<NextReview>): NextReview => ({
  ticker: "ADBE",
  cik: "0000796343",
  status: "scheduled",
  due_from: "2026-12-17",
  triggers: [],
  deferred: false,
  last_look: "2026-12-10",
  reviewed: true,
  every_days: 7,
  note: null,
  notes: [],
  ...over,
});
const res = (reviews: NextReview[], notes: string[] = []): NextReviews => ({ build_id: "b", session: SESSION, processed_through: SESSION, reviews, notes });

const DUE = row({
  status: "due_now",
  due_from: SESSION,
  triggers: [
    { kind: "new_evidence", detail: "1 not yet reviewed: 10-Q filed 2026-12-09." },
    { kind: "price_move", detail: "The close moved 2.4σ against its 60-session range." },
  ],
});
const UNSET = row({ status: "unavailable", due_from: null, last_look: null, reviewed: null, every_days: null, note: { code: "no_decision", message: "held with no decision on record: nothing to review it by" } });

const block = (ticker: string, body: NextReviews) => textOf(renderWith(createElement(NextReviewBlock, { ticker }), [[nextReviewsKey, body]]));

function renderError(el: ReactElement, error: Error): string {
  // A failed read stays failed on mount (no retry), as the page shows it once the retries are spent.
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, retryOnMount: false, staleTime: Infinity } } });
  client.getQueryCache().build(client, { queryKey: [...nextReviewsKey] }).setState({ status: "error", error, fetchStatus: "idle" });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, el));
}

describe("a holding's next review, in words", () => {
  it("due now names what fires, then each trigger in code's words", () => {
    expect(nextReviewTitle(DUE)).toBe("Due now: new filings and a large price move");
    expect(nextReviewTitle(row({ status: "due_now", triggers: [{ kind: "scheduled", detail: "x" }] }))).toBe("Due now: on schedule");
    const text = block("ADBE", res([DUE]));
    expect(text).toContain("Next review: due now: new filings and a large price move");
    expect(text).toContain(`Due at this session (${SESSION}), for the reasons below.`);
    expect(text).toContain("New filings. 1 not yet reviewed: 10-Q filed 2026-12-09.");
    expect(text).toContain("A large price move. The close moved 2.4σ against its 60-session range.");
  });

  it("due now past the session's limit says it waits for the next session", () => {
    expect(nextReviewReason({ ...DUE, deferred: true }, SESSION)).toContain("the session's limit on reviews is reached: it waits for the next session");
  });

  it("a trigger kind the page doesn't know shows as itself", () => {
    expect(nextReviewTitle(row({ status: "due_now", triggers: [{ kind: "spread_wide" as never, detail: "x" }] }))).toBe("Due now: spread wide");
  });

  it("scheduled gives the engine's date and why it falls there", () => {
    const text = block("ADBE", res([row({})]));
    expect(text).toContain("Next review: on or after 2026-12-17");
    expect(text).toContain("7 days after its last review, on 2026-12-10. It runs at the first session on or after 2026-12-17, sooner if");
    expect(nextReviewReason(row({ reviewed: false }), SESSION)).toContain("the decision that last traded it, on 2026-12-10 (it has no review yet)");
  });

  it("the date is the API's: a scheduled row says the date it is sent, whatever the last look", () => {
    // 2026-12-10 + 7 would be 2026-12-17; the page must not add it up itself.
    expect(block("ADBE", res([row({ due_from: "2026-12-21" })]))).toContain("on or after 2026-12-21");
  });

  it("no date shows the engine's reason and never a date, even when the row carries a last look", () => {
    const text = block("ADBE", res([{ ...UNSET, last_look: "2026-12-10", every_days: 7 }]));
    expect(text).toBe("Next review: no date Held with no decision on record: nothing to review it by.");
    expect(text).not.toMatch(/\d{4}-\d{2}-\d{2}/);
    const open = { ...UNSET, note: { code: "open_trade" as const, message: "an order in it is waiting to fill" } };
    expect(block("ADBE", res([open]))).toContain("An order in it is waiting to fill.");
    expect(nextReviewReason({ ...UNSET, note: null }, SESSION)).toBe("The review check gave no date and no reason.");
  });

  it("a ticker the check doesn't list has no next review, and says so", () => {
    expect(nextReviewFor(res([row({})]), "MSFT")).toBeNull();
    expect(block("MSFT", res([row({})]))).toContain(notListed("MSFT", SESSION));
    expect(notListed("MSFT", SESSION)).toBe("The review check for 2026-12-11 doesn't list MSFT: it lists the fund's holdings only, so MSFT has no next review.");
  });

  it("what couldn't be checked is said, the row's and the fund's", () => {
    const text = block("ADBE", res([row({ notes: ["filings unread for ADBE"] })], ["the fund is processed through 2026-12-10; a review run would first bring it to 2026-12-11"]));
    expect(text).toContain("Not checked: Filings unread for ADBE.");
    expect(text).toContain("Not checked: The fund is processed through 2026-12-10; a review run would first bring it to 2026-12-11.");
  });

  it("with no fund it says no review is due; another failure says it couldn't be read", () => {
    const el = createElement(NextReviewBlock, { ticker: "ADBE" });
    expect(textOf(renderError(el, new ApiError("http", 404, null, "No fund yet")))).toContain("No fund yet, so no review is due.");
    expect(textOf(renderError(el, new ApiError("network", null, null, "down")))).toContain("The next review couldn't be read just now.");
  });

  it("shows nothing while it loads", () => {
    expect(renderWith(createElement(NextReviewBlock, { ticker: "ADBE" }), [])).toBe("");
  });

  it("sentence() capitalises an engine clause and ends it once", () => {
    expect(sentence("held, nothing new")).toBe("Held, nothing new.");
    expect(sentence("Already one.")).toBe("Already one.");
  });
});

describe("where it shows", () => {
  const room = roomJson as unknown as { debates: unknown; debate: Record<string, { debate: Debate }> };
  const cache = [[queryKeys.debates, room.debates] as const, ...Object.entries(room.debate).map(([id, b]) => [queryKeys.debate(id), b] as const)];

  it("in the holding's thesis panel on /fund, after the last review", () => {
    const html = renderWith(createElement(HoldingThesis, { ticker: "ADBE" }), [...cache, [nextReviewsKey, res([DUE])]]);
    const text = textOf(html);
    expect(text).toContain("Next review: due now: new filings and a large price move");
    expect(text.indexOf("Last reviewed")).toBeLessThan(text.indexOf("Next review:"));
  });

  it("in its own fold for a holding no debate states a thesis on, the mock fund's own row", () => {
    const body = mock as unknown as NextReviews;
    const html = renderWith(createElement(HoldingThesis, { ticker: "SYN0003" }), [...cache, [nextReviewsKey, body]]);
    expect(html).toContain('data-next-review-fold="SYN0003"');
    expect(html).toContain('data-status="unavailable"');
    expect(textOf(html)).toContain("Next review: no date Held with no decision on record: nothing to review it by.");
  });

  it("under 'Why this review' in the room, after the review's own triggers", () => {
    const review = Object.values(room.debate).map((b) => b.debate).find((d) => d.kind === "review" && (d.triggers ?? []).length > 0)!;
    const html = renderWith(createElement(ReviewTriggers, { debate: review }), [[nextReviewsKey, res([row({ ticker: review.ticker })])]]);
    const text = textOf(html);
    expect(text).toMatch(/^Why this review/);
    expect(text).toContain("Next review: on or after 2026-12-17");
    expect(html.indexOf("data-trigger=")).toBeLessThan(html.indexOf("data-next-review="));
  });
});
