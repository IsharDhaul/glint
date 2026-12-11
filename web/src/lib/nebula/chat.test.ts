import { describe, expect, it } from "vitest";
import nebulaJson from "../../../mocks/nebula.json";
import type { NebulaMockFile } from "@/mocks/nebula";
import { chatsByDay, type Figure, groundingReasons, type Item, linkFigures, linkParagraphs, modelLabel, printed, replies, stepLine, titleFrom, working, workingText } from "./chat";

const file = nebulaJson as unknown as NebulaMockFile;
const stored = file.conversations[0]!;
const fig = (id: string, text: string): Figure => ({ id, label: id, text, value: null, unit: null, source: "metric", ticker: "ADBE", metric_id: null, line_item: null, basis: null, period_end: null, tag: null, accession: null, note: null, choice: false });

describe("replies", () => {
  it("groups a stored chat into one reply: the question, four steps each with its result, the answer", () => {
    const rs = replies(stored.items);
    expect(rs).toHaveLength(1);
    expect(rs[0]!.user?.text).toBe("What protects Adobe's margin?");
    expect(rs[0]!.steps.map((s) => s.call.tool)).toEqual(["find_company", "company_snapshot", "filing_text", "comps"]);
    expect(rs[0]!.steps.every((s) => s.result !== null)).toBe(true);
    expect(rs[0]!.end?.kind).toBe("answer");
    expect(working(rs)).toBeNull();
  });

  it("orders by seq, ignores an item sent twice, and leaves a reply with no end as the one working", () => {
    const items = stored.items.slice(0, 4); // user, call 1, result 1, call 2
    const shuffled = [items[3]!, items[1]!, items[0]!, items[2]!, items[1]!];
    const rs = replies(shuffled);
    expect(rs[0]!.steps).toHaveLength(2);
    expect(rs[0]!.steps[1]!.result).toBeNull();
    expect(working(rs)).toBe(rs[0]);
    expect(workingText(rs[0]!)).toBe("Reading ADBE’s metrics…");
  });

  it("says what is happening before the first step and between rounds", () => {
    const user = stored.items[0]!;
    expect(workingText(replies([user])[0]!)).toBe("Nebula is reading your question…");
    expect(workingText(replies(stored.items.slice(0, 3))[0]!)).toBe("Nebula is working from what the tools printed…");
  });

  it("keeps two turns apart", () => {
    const second: Item[] = stored.items.map((it) => ({ ...it, id: `${it.id}-2`, seq: it.seq + 100, turn_id: "t2" }));
    expect(replies([...second, ...stored.items]).map((r) => r.turnId)).toEqual([stored.items[0]!.turn_id, "t2"]);
  });
});

describe("stepLine", () => {
  const call = (tool: string, input: Record<string, unknown>) => ({ call_id: "c", tool, label: "The engine's own words", input });
  const ok = { call_id: "c", tool: "x", ok: true, summary: "14 figures", figures: [], excerpts: [], view: null, error: null };
  it("says the step while it runs and once done, for each tool", () => {
    expect(stepLine({ call: call("company_snapshot", { ticker: "adbe" }), result: null })).toBe("Reading ADBE’s metrics");
    expect(stepLine({ call: call("company_snapshot", { ticker: "ADBE" }), result: ok })).toBe("Read ADBE’s metrics · 14 figures");
    expect(stepLine({ call: call("metric_history", { ticker: "ADBE", metric: "gross_margin" }), result: null })).toBe("Reading ADBE’s gross margin history");
    expect(stepLine({ call: call("run_screen", { preset: "Quality compounders" }), result: ok })).toBe("Ran Quality compounders · 14 figures");
    expect(stepLine({ call: call("find_company", { query: "Adobe" }), result: null })).toBe("Looking up “Adobe”");
    expect(stepLine({ call: call("build_meta", {}), result: null })).toBe("Reading what the build holds");
  });
  it("falls back to the engine's label for a tool it doesn't know or an input without its ticker", () => {
    expect(stepLine({ call: call("new_tool", {}), result: null })).toBe("The engine's own words");
    expect(stepLine({ call: call("prices", {}), result: ok })).toBe("The engine's own words · 14 figures");
  });
  it("says why a tool had nothing", () => {
    expect(stepLine({ call: call("filing_text", { ticker: "ADBE" }), result: { ...ok, ok: false, summary: "", error: "not fetched yet" } })).toBe("Read ADBE’s annual report · not fetched yet");
  });
});

describe("linkFigures", () => {
  it("links each cited figure where its text stands as a whole token", () => {
    const segs = linkFigures("ROIC is 38.9%, and 8.9% is the margin.", [fig("a", "8.9%"), fig("b", "38.9%")]);
    expect(segs.filter((s) => s.figure).map((s) => [s.text, s.figure!.id])).toEqual([
      ["38.9%", "b"],
      ["8.9%", "a"],
    ]);
    expect(segs.map((s) => s.text).join("")).toBe("ROIC is 38.9%, and 8.9% is the margin.");
  });
  it("gives two figures that print the same their places in the order cited", () => {
    const segs = linkFigures("TTM 89.3%; FY 89.3%.", [fig("ttm", "89.3%"), fig("fy", "89.3%")]);
    expect(segs.filter((s) => s.figure).map((s) => s.figure!.id)).toEqual(["ttm", "fy"]);
  });
  it("never links a figure inside a longer number or after a sign", () => {
    expect(linkFigures("It fell −8.7% and 18.7% and 8.75", [fig("a", "8.7")]).some((s) => s.figure)).toBe(false);
    expect(linkFigures("At $217.81.", [fig("p", "$217.81")]).find((s) => s.figure)?.text).toBe("$217.81");
  });
  it("never links inside a longer number written with commas", () => {
    expect(linkFigures("Revenue was 1,234,567 then 1,234.", [fig("r", "1,234")]).find((s) => s.figure)?.text).toBe("1,234");
    expect(linkFigures("Revenue was 1,234,567.", [fig("r", "1,234")]).some((s) => s.figure)).toBe(false);
    expect(linkFigures("It was 1,234, then less.", [fig("r", "1,234")]).some((s) => s.figure)).toBe(true);
  });
  it("links across paragraphs as one answer: two figures that print the same keep their order", () => {
    const paras = linkParagraphs("The TTM margin is 89.3%.\n\nIn FY2025 it was 89.3% too.", [fig("ttm", "89.3%"), fig("fy", "89.3%")]);
    expect(paras).toHaveLength(2);
    expect(paras.map((p) => p.filter((s) => s.figure).map((s) => s.figure!.id))).toEqual([["ttm"], ["fy"]]);
    expect(paras.map((p) => p.map((s) => s.text).join(""))).toEqual(["The TTM margin is 89.3%.", "In FY2025 it was 89.3% too."]);
  });
  it("links every cited figure in the mock's answer", () => {
    const end = stored.items.find((i) => i.answer)!;
    const { figures } = printed(stored.items);
    // An answer cites figures and filing excerpts; the figures are the ones linked in its prose.
    const cited = end.answer!.cites.flatMap((id) => (figures.has(id) ? [figures.get(id)!] : []));
    expect(cited.length).toBeGreaterThan(0);
    const linked = linkFigures(end.answer!.text, cited).filter((s) => s.figure);
    expect(linked.map((s) => s.figure!.id).sort()).toEqual(cited.map((f) => f.id).sort());
  });
});

describe("titleFrom (CHAT.md C8)", () => {
  it("keeps a short message whole, on one line", () => expect(titleFrom("  What protects\nAdobe's margin? ")).toBe("What protects Adobe's margin?"));
  it("cuts a long one at a word, with an ellipsis", () => {
    const t = titleFrom("word ".repeat(40), 30);
    expect(t.length).toBeLessThanOrEqual(30);
    expect(t.endsWith("word…")).toBe(true);
  });
});

describe("the rest", () => {
  it("names a model by Anthropic's name, or its id when the options don't list it", () => {
    expect(modelLabel(file.options, "claude-opus-5-5")).toBe("Opus 5.5");
    expect(modelLabel(file.options, "claude-x")).toBe("claude-x");
  });
  it("says each grounding reason once", () => {
    expect(groundingReasons({ reason: "grounding_failed", message: "", grounding: { passed: false, attempts: 2, reasons: ["a", "a", "b"], fallback: true } })).toEqual(["a", "b"]);
  });
  it("groups chats by the day of their last message, newest first", () => {
    const now = new Date("2026-12-11T15:00:00Z");
    const s = (id: string, updated_at: string) => ({ ...stored.conversation, id, updated_at });
    const g = chatsByDay([s("old", "2026-12-04T14:00:00Z"), s("today", "2026-12-11T14:00:00Z"), s("yest", "2026-12-10T14:00:00Z"), s("today2", "2026-12-11T09:00:00Z")], now);
    expect(g.map((x) => [x.label, x.items.map((c) => c.id)])).toEqual([
      ["Today", ["today", "today2"]],
      ["Yesterday", ["yest"]],
      ["4 Dec 2026", ["old"]],
    ]);
  });
});
