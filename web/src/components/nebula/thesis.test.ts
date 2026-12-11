import { createElement } from "react";
import { describe, expect, it } from "vitest";
import { queryKeys } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatFrac } from "@/lib/format";
import { type Debate, turnHeadline } from "@/lib/room";
import { plan, turnTitle } from "@/components/room/session";
import roomJson from "../../../mocks/room.json";
import { HoldingThesis } from "./HoldingThesis";
import { renderWith, textOf } from "./render";
import { listLine, REASONS_READ } from "./RoomParts";
import { debatesOn, isHold, latestThesis, noActionTurn, uncheckedRevision } from "./thesis";
import { NoActionBlock, TurnFields } from "./ThesisFields";
import { evidenceRef, reasonLong, reasonShort, REASON_LONG, REASON_SHORT, triggerTitle } from "./words";

type S = components["schemas"];
const room = roomJson as unknown as { debates: S["DebateListResponse"]; debate: Record<string, S["DebateResponse"]> };
const body = (id: string) => room.debate[id]!.debate as Debate;

// The hand-built room mock (docs/decisions/WT-69.md): recorded debates, replayed.
const FORCED = "00000000000000000000000000000691"; // ADBE, forced to no action at the revision (0.52 < 0.55)
const SYN_NO_ACTION = "00000000000000000000000000000692"; // SYN0001, the analyst's own no action
const HOLD = "000000000000000000000000b2d05e28"; // ADBE review: held, no new evidence
const REVIEW_TRADE = "000000000000000000000000ee6b2894"; // ADBE review: proposes a trim, waits for you
const PROMPT2 = "0000000000000000000000003b9aca05"; // ADBE, stored before WT-64: no decision fields

const cache = () => [[queryKeys.debates, room.debates] as const, ...Object.entries(room.debate).map(([id, b]) => [queryKeys.debate(id), b] as const)];

describe("the room mock holds what WT-69 shows", () => {
  it("an awaiting decision, a hold, a forced no action and a trade from a review", () => {
    expect(body(PROMPT2).status).toBe("awaiting_decision");
    expect(isHold(body(HOLD))).toBe(true);
    expect(noActionTurn(body(FORCED))?.no_action).toMatchObject({ forced: true, reason: "LOW_PROBABILITY" });
    expect(body(REVIEW_TRADE)).toMatchObject({ kind: "review", status: "awaiting_decision" });
    expect(room.debates.debates.map((d) => d.id).sort()).toEqual(Object.keys(room.debate).sort());
  });
});

describe("a holding's thesis", () => {
  const adbe = debatesOn("ADBE", room.debates.debates).map((s) => body(s.id));

  it("takes each part from the newest turn that states it, and keeps where it came from", () => {
    const t = latestThesis(adbe)!;
    expect(t.latest.id).toBe(FORCED); // the newer debate (stored before WT-64) states none
    expect(t.estimate?.value).toEqual({ p: 0.52, upside: 0.3, downside: -0.25 });
    expect(t.estimate?.turn.order).toBe(3); // the revision, not the first proposal
    expect(t.kill?.value[0]?.trigger).toBe("stop_loss:-0.25");
    expect(t.review?.id).toBe(REVIEW_TRADE);
  });

  it("orders by time, not by string, and keeps ties stable", () => {
    const s = (id: string, created_at: string) => ({ id, ticker: "X", status: "decided" as const, created_at, kind: "proposal" as const });
    const list = [s("a", "2026-12-07T23:00:00Z"), s("b", "2026-12-07T23:00:00.500Z"), s("c", "2026-12-07T23:00:00Z"), s("d", "2026-12-08T00:00:00Z")];
    expect(debatesOn("X", list).map((d) => d.id)).toEqual(["d", "b", "c", "a"]);
    expect(debatesOn("X", [...list].reverse()).map((d) => d.id)).toEqual(["d", "b", "c", "a"]);
    expect(debatesOn("X", [{ ...s("r", "2026-12-09T00:00:00Z"), status: "running" as const }])).toEqual([]);
  });

  it("names a newer debate that states no thesis, and how each source ended", () => {
    const text = textOf(renderWith(createElement(HoldingThesis, { ticker: "ADBE" }), cache()));
    expect(text).toContain("From the debate of 2026-12-07, ended with no action: below the probability threshold.");
    expect(text).toContain("Newer than these: the debate of 2026-12-07, waiting for your decision, which states no thesis.");
    expect(text).toContain("Illustrative");
    expect(text).toContain("written by a model");
  });

  it("is null when no debate states one", () => {
    expect(latestThesis([body(PROMPT2)])).toBeNull();
    expect(latestThesis([])).toBeNull();
  });

  it("labels the probability and the range as Nebula's estimates", () => {
    const html = renderWith(createElement(HoldingThesis, { ticker: "ADBE" }), cache());
    const text = textOf(html);
    expect(text).toContain(`Chance the thesis plays out by the review: ${formatFrac(0.52)} Nebula's estimate`);
    expect(text).toContain(`good case ${formatFrac(0.3)}, bad case ${formatFrac(-0.25)} Nebula's estimates`);
    expect(text).toContain("Sell if it falls 25.0% from cost");
    expect(text).toContain("Last reviewed");
    expect(text).not.toMatch(/Next review:/); // nothing until the engine's next review is read (nextReview.test.ts)
  });

  it("has no thesis panel when nothing on the name states a thesis, only the next review's fold", () => {
    const html = renderWith(createElement(HoldingThesis, { ticker: "SYN0003" }), cache());
    expect(html).not.toContain("data-thesis");
    expect(html).toContain('data-next-review-fold="SYN0003"');
    expect(textOf(html)).toBe("Next review of SYN0003");
  });
});

describe("turn fields in the transcript", () => {
  it("labels every estimate and shows the threshold the record holds", () => {
    const d = body(FORCED);
    const turn = noActionTurn(d)!;
    const text = textOf(renderWith(createElement(TurnFields, { turn, debate: d }), []));
    expect(text).toContain("No action: the thesis is less likely than the fund's threshold asks.");
    expect(text).toContain(`its chance the thesis plays out, ${formatFrac(0.52)} (Nebula's estimate), is below the fund's threshold of ${formatFrac(0.55)}`);
    expect(text.match(/Nebula's estimate/g)?.length).toBeGreaterThanOrEqual(3);
  });

  it("never hard-codes the threshold", () => {
    const d = body(FORCED);
    const turn = noActionTurn(d)!;
    const moved = { ...turn, no_action: { ...turn.no_action!, min_p_thesis: 0.6 } };
    expect(textOf(renderWith(createElement(NoActionBlock, { turn: moved, debate: d }), []))).toContain(`threshold of ${formatFrac(0.6)}`);
  });

  it("a revision's probability says the threshold applies to the first proposal, never a pass", () => {
    // Since 2026-12-11 a revision isn't compared with the threshold: the same debate, as the rule
    // now runs it, has the revision go on with no no-action record.
    const d = body(FORCED);
    const revision = { ...noActionTurn(d)!, no_action: null };
    const now = { ...d, turns: d.turns.map((t) => (t.order === revision.order ? revision : t)) };
    expect(uncheckedRevision(revision, now)).toBe(true);
    const text = textOf(renderWith(createElement(TurnFields, { turn: revision, debate: now }), []));
    expect(text).toContain(`Revised to ${formatFrac(0.52)}; the threshold applies to the first proposal`);
    expect(text).not.toMatch(/threshold[^.]*(passe[sd]|clear|above|below)|(passe[sd]|clear|above|below)[^.]*threshold/);
    const first = now.turns.find((t) => t.agent === "analyst" && t.order < revision.order)!;
    expect(uncheckedRevision(first, now)).toBe(false);
    expect(textOf(renderWith(createElement(TurnFields, { turn: first, debate: now }), []))).not.toContain("first proposal");
  });

  it("a revision stored under the earlier rule, forced by the threshold, is shown as it was decided", () => {
    const d = body(FORCED);
    const turn = noActionTurn(d)!;
    expect(uncheckedRevision(turn, d)).toBe(false);
    expect(textOf(renderWith(createElement(TurnFields, { turn, debate: d }), []))).not.toContain("applies to the first proposal");
  });

  it("a review's turns are not revisions of a proposal", () => {
    const d = body(REVIEW_TRADE);
    expect(d.turns.every((t) => !uncheckedRevision(t, d))).toBe(true);
  });

  it("a hold says so, in the analyst's words", () => {
    const d = body(HOLD);
    const text = textOf(renderWith(createElement(TurnFields, { turn: noActionTurn(d)!, debate: d }), []));
    expect(text).toContain("Held: nothing is new since the last review.");
    expect(text).toContain("The review was triggered only by the calendar");
    expect(text).toContain(`${formatFrac(0.58)} Nebula's estimate`);
    expect(text).toContain("It cites no filing evidence.");
  });

  it("a review's trade shows what's new, the case against and the evidence it cites, by filing", () => {
    const d = body(REVIEW_TRADE);
    const turn = d.turns.find((t) => t.agent === "analyst")!;
    const html = renderWith(createElement(TurnFields, { turn, debate: d }), []);
    const text = textOf(html);
    expect(text).toContain("What's new since the last look");
    expect(text).toContain("The case against");
    expect(text).toContain("Evidence it cites · 4 items");
    expect(text).toContain("Outlook sentence, accession 0000796343-26-000147, adbeex991q326.htm, characters 1,201 to 1,248");
    expect(html).toContain("https://www.sec.gov/Archives/edgar/data/796343/000079634326000147/0000796343-26-000147-index.htm");
  });

  it("a turn stored before WT-64 shows nothing new", () => {
    const d = body(PROMPT2);
    expect(renderWith(createElement(TurnFields, { turn: d.turns[0]!, debate: d }), [])).toBe("");
  });
});

describe("the room's plan and headings for the new states", () => {
  it("a hold: the analyst reviews and holds; nothing after it ran", () => {
    const d = body(HOLD);
    const p = plan(d);
    expect(p[0]).toMatchObject({ key: "propose", label: "Analyst reviews", state: "done", note: "Held" });
    expect(p.slice(1).every((s) => s.state === "stopped")).toBe(true);
    const t = d.turns[0]!;
    expect(turnTitle(t, 0, "review")).toBe("Analyst reviews");
    expect(turnHeadline(t, 0, "review")).toBe("Holds");
  });

  it("forced at the revision: the revision is the last step, its proposal heading kept", () => {
    const d = body(FORCED);
    const p = plan(d);
    expect(p.find((s) => s.key === "revise")).toMatchObject({ state: "done", note: "No action" });
    expect(p.find((s) => s.key === "check-revision")?.state).toBe("stopped");
    expect(p.find((s) => s.key === "decide")?.state).toBe("stopped");
    const t = noActionTurn(d)!;
    expect(turnHeadline(t, 1)).toMatch(/^Revises to /);
  });

  it("the analyst's own no action, and no action with no turn that says it", () => {
    const d = body(SYN_NO_ACTION);
    expect(turnHeadline(d.turns[0]!, 0)).toBe("Proposes no trade");
    expect(plan(d)[0]).toMatchObject({ state: "done", note: "No action" });
    const bare = { ...d, turns: d.turns.map((t) => ({ ...t, no_action: null })) };
    expect(plan(bare).filter((s) => s.state === "pending")).toEqual([]);
  });

  it("a trim and a sale say what they propose, and a revision says it revised", () => {
    const t = body(REVIEW_TRADE).turns.find((x) => x.agent === "analyst")!;
    expect(turnHeadline(t, 0, "review")).toBe("Proposes trimming to 2.0% of the fund");
    expect(turnHeadline(t, 1, "review")).toBe("Revises to trimming to 2.0% of the fund");
    expect(turnHeadline({ ...t, output: { ...t.output, action: "sell" } }, 0)).toBe("Proposes selling the holding");
  });

  it("the list reads a bounded number of debates for their reasons", () => {
    expect(REASONS_READ).toBeLessThanOrEqual(20);
  });
});

describe("codes in words", () => {
  it("every reason has a long and a short form; an unknown code is shown, not hidden", () => {
    for (const r of Object.keys(REASON_LONG)) expect(REASON_SHORT[r as keyof typeof REASON_SHORT]).toBeTruthy();
    expect(reasonLong("SOME_NEW_REASON")).toBe("some new reason");
    expect(reasonShort("NO_NEW_EVIDENCE")).toBe("no new evidence");
    expect(triggerTitle("price_move")).toBe("A large price move");
  });

  it("reads an evidence id into its filing and offsets", () => {
    expect(evidenceRef("press_release:0000796343-26-000144:adbeex9918-k9826.htm:61-122")).toEqual({
      id: "press_release:0000796343-26-000144:adbeex9918-k9826.htm:61-122",
      kind: "Press release",
      accession: "0000796343-26-000144",
      document: "adbeex9918-k9826.htm",
      start: 61,
      end: 122,
    });
    expect(evidenceRef("filing:0000796343-26-000144")).toMatchObject({ kind: "Filing", accession: "0000796343-26-000144", document: null, start: null });
    expect(evidenceRef("odd")).toMatchObject({ kind: "odd", accession: null });
  });

  it("list lines: a hold, a no action, a review's trade, anything else", () => {
    const s = (id: string) => room.debates.debates.find((d) => d.id === id)!;
    expect(listLine(s(HOLD), body(HOLD), "No action")).toBe("Held · no new evidence");
    expect(listLine(s(HOLD), undefined, "No action")).toBe("Held");
    expect(listLine(s(FORCED), body(FORCED), "No action")).toBe("No action · below the probability threshold");
    expect(listLine(s(SYN_NO_ACTION), body(SYN_NO_ACTION), "No action")).toBe("No action · conflicting filings");
    expect(listLine(s(REVIEW_TRADE), body(REVIEW_TRADE), "Waiting for you")).toBe("Review · Waiting for you");
    expect(listLine(s(PROMPT2), body(PROMPT2), "Waiting for you")).toBe("Waiting for you");
  });
});
