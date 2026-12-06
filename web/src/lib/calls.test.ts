import { describe, expect, it } from "vitest";
import detail from "../../mocks/calls_detail.json";
import stress from "../../mocks/calls_stress.json";
import list from "../../mocks/calls.json";
import { byCompany, crowding, featureOf, layout, type Call, type CallSummary, questions, quarterLabel, runs, spanPosition, type StressRead } from "./calls";

const ID = "fict-03-2026q3";
const call = (detail as unknown as Record<string, { call: Call }>)[ID]!.call;
const read = (stress as unknown as Record<string, { read: StressRead }>)[ID]!.read;

describe("call reader helpers", () => {
  it("groups calls by company, oldest call first", () => {
    const groups = byCompany(list.calls as unknown as CallSummary[]);
    expect(groups).toHaveLength(12);
    for (const g of groups) {
      expect(g.calls).toHaveLength(8);
      expect(g.calls.map((c) => c.call_date)).toEqual([...g.calls.map((c) => c.call_date)].sort());
    }
  });

  it("says a quarter the way people do", () => {
    expect(quarterLabel("2026Q3")).toBe("Q3 2026");
    expect(quarterLabel("odd")).toBe("odd");
  });

  it("lays turns end to end across the whole call", () => {
    const where = layout(call.segments);
    const boxes = call.segments.map((s) => where.get(s.order)!);
    expect(boxes[0]!.start).toBe(0);
    boxes.slice(1).forEach((b, i) => expect(b.start).toBeCloseTo(boxes[i]!.start + boxes[i]!.width, 10));
    expect(boxes.at(-1)!.start + boxes.at(-1)!.width).toBeCloseTo(1, 10);
  });

  it("the marks reconcile with the read's own rate: hedging words per 1,000 management words", () => {
    const side = new Map(call.participants.map((p) => [p.name, p.side]));
    const where = layout(call.segments);
    for (const section of ["prepared", "qa"] as const) {
      const turns = call.segments.filter((s) => s.section === section && side.get(s.speaker) === "management");
      const total = turns.reduce((n, s) => n + where.get(s.order)!.words, 0);
      const orders = new Set(turns.map((s) => s.order));
      const marks = read.evidence.filter((e) => e.feature === "hedging" && orders.has(e.segment_order)).length;
      expect((marks / total) * 1000).toBeCloseTo(featureOf(read, "hedging", section)!.rate_per_1000!, 6);
    }
  });

  it("finds a feature by section and the Q&A minus prepared gap", () => {
    expect(featureOf(read, "hedging", "qa")!.section).toBe("qa");
    expect(featureOf(read, "hedging", null)!.name).toBe("hedging_qa_minus_prepared");
    expect(featureOf(read, "nope", "qa")).toBeNull();
  });

  it("every evidence span is the text it claims, and lands inside its turn", () => {
    const where = layout(call.segments);
    for (const e of read.evidence) {
      const seg = call.segments.find((s) => s.order === e.segment_order)!;
      expect(seg.text.slice(e.start, e.end)).toBe(e.text);
      const p = spanPosition(e, call.segments, where)!;
      const box = where.get(e.segment_order)!;
      expect(p).toBeGreaterThanOrEqual(box.start);
      expect(p).toBeLessThanOrEqual(box.start + box.width);
    }
  });

  it("cuts a turn into plain and marked runs that rebuild the text", () => {
    const seg = call.segments.find((s) => read.evidence.some((e) => e.segment_order === s.order && e.feature === "hedging"))!;
    const spans = read.evidence.filter((e) => e.segment_order === seg.order && e.feature === "hedging");
    const cut = runs(seg.text, spans);
    expect(cut.map((r) => r.text).join("")).toBe(seg.text);
    expect(cut.filter((r) => r.mark).map((r) => r.text)).toEqual(spans.map((s) => s.text));
    // A span outside the text or overlapping an earlier one is skipped, never guessed.
    expect(runs("abc", [{ segment_order: 0, start: 1, end: 9, text: "x", feature: "hedging" } as never]).every((r) => !r.mark)).toBe(true);
  });

  it("counts neighbours for fog thickness", () => {
    expect(crowding([0.1, 0.11, 0.5])).toEqual([1, 1, 0]);
  });

  it("lists the analysts' questions; a build without labels says none", () => {
    const qs = questions(call, read);
    expect(qs.length).toBeGreaterThan(0);
    expect(qs.map((q) => q.number)).toEqual(qs.map((_, i) => i + 1));
    expect(qs.every((q) => q.label === null)).toBe(read.questions?.length === 0);
    const labelled = questions(call, { ...read, questions: [{ question_order: qs[0]!.order, answer_order: qs[0]!.order + 1, label: "deflected", span: read.evidence[0]! }] });
    expect(labelled[0]!.label).toBe("deflected");
    expect(labelled[0]!.answerOrder).toBe(qs[0]!.order + 1);
  });
});
