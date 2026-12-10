import { createElement } from "react";
import { describe, expect, it } from "vitest";
import { formatFrac, formatPp, formatScore, formatUsd } from "@/lib/format";
import mock from "../../../mocks/fund_scorecard.json";
import { scorecardKey } from "./api";
import { renderWith, textOf } from "./render";
import { afterTitle, chartLines, debateCounts, NOTICE_TITLE, orderedBooks, type Scorecard, scoreText, sortNotices } from "./scorecard";
import { ScorecardPanel } from "./ScorecardPanel";

type Body = { build_id: string; scorecard: Scorecard };
const body = mock as unknown as Body;
const sc = body.scorecard;
const render = (b: Body = body) => renderWith(createElement(ScorecardPanel), [[scorecardKey, b]]);
const withNotices = (notices: Scorecard["notices"]): Body => ({ ...body, scorecard: { ...sc, notices } });

describe("the scorecard's notices, in words", () => {
  it("says 'Too early to tell' with the engine's own sentence while the scorecard says so", () => {
    const text = textOf(render());
    const early = sc.notices.find((n) => n.code === "too_early")!;
    expect(text).toContain("Too early to tell");
    expect(text).toContain(afterTitle(early.message, "Too early to tell"));
    expect(text).not.toContain("Too early to tell Too early to tell");
  });

  it("drops 'Too early to tell' once the scorecard stops saying it", () => {
    const html = render(withNotices(sc.notices.filter((n) => n.code !== "too_early")));
    expect(textOf(html)).not.toContain("Too early to tell");
    expect(html).not.toContain('data-notice="too_early"');
  });

  it("labels the chart 'Shadow books, not a backtest' and keeps the engine's sentence beneath it", () => {
    const html = render();
    const shadow = sc.notices.find((n) => n.code === "shadow_books")!;
    expect(html).toMatch(/<figcaption[^>]*>.*Shadow books, not a backtest/s);
    expect(textOf(html)).toContain(shadow.message);
  });

  it("shows a notice about one book under that book's label", () => {
    const text = textOf(render());
    for (const n of sc.notices.filter((x) => x.book)) {
      const label = sc.books.find((b) => b.id === n.book)!.label;
      expect(text).toContain(`${label}: ${NOTICE_TITLE[n.code]}. ${afterTitle(n.message, NOTICE_TITLE[n.code])}`);
    }
  });

  it("shows every notice the engine sends, each code in words, and none it doesn't", () => {
    const codes = ["shadow_books", "too_early", "no_risk_ratios", "no_screen_run", "carried_forward", "no_ranks", "conviction_not_probability"] as const;
    const notices = codes.map((code, i) => ({ code, message: `Engine sentence ${i}.`, book: null }));
    const text = textOf(render(withNotices(notices)));
    for (const [i, code] of codes.entries()) {
      expect(text).toContain(NOTICE_TITLE[code]);
      expect(text).toContain(`Engine sentence ${i}.`);
    }
    expect(textOf(render(withNotices([])))).not.toMatch(/Engine sentence|No risk ratios yet|carried forward\./);
  });

  it("keeps 'Conviction is not a probability' with the calibration", () => {
    const n = sortNotices(sc.notices);
    expect(n.conviction?.code).toBe("conviction_not_probability");
    expect(textOf(render())).toContain(sc.calibration.label);
  });
});

describe("the figures are the engine's, formatted, never recomputed", () => {
  it("shows each book's return, excess and Sharpe as the API gives them", () => {
    const text = textOf(render());
    for (const b of sc.books) {
      expect(text).toContain(formatFrac(b.total_return.value!));
      if (b.id !== "spy") expect(text).toContain(formatPp(b.excess_return_vs_spy.value!));
      expect(text).toContain(formatScore(b.sharpe.value!));
    }
    expect(text).toContain(`standard error ${formatScore(sc.books[0]!.sharpe_standard_error.value!)}`);
  });

  it("shows a null figure as missing, with the engine's reason, never as zero", () => {
    const b = { ...sc.books[0]!, sharpe: { ...sc.books[0]!.sharpe, value: null, note: { code: "INSUFFICIENT_HISTORY" as const, message: "Fewer than 63 daily returns" } } };
    const html = render({ ...body, scorecard: { ...sc, books: [b, ...sc.books.slice(1)] } });
    expect(html).toContain("—");
    expect(textOf(html)).toContain("Fewer than 63 daily returns");
  });

  it("puts the accent on the fund alone", () => {
    const html = render();
    expect(html.match(/stroke-brand/g)?.length).toBe(2); // its line and its key
    expect(html).toMatch(/data-line="fund"[^>]*stroke-brand/);
    for (const id of ["spy", "equal_weight_screen", "screen_rules"]) expect(html).not.toMatch(new RegExp(`data-line="${id}"[^>]*stroke-brand`));
  });

  it("process figures come with their definitions", () => {
    const text = textOf(render());
    for (const v of [sc.process.withheld_turn_rate, sc.process.orders_cut, sc.process.cost_per_decision]) expect(text).toContain(v.definition);
    expect(text).toContain(formatUsd(sc.process.cost_per_decision.value!));
  });
});

describe("pure helpers", () => {
  it("orders the books fund, SPY, then the shadow books", () => {
    expect(orderedBooks([...sc.books].reverse()).map((b) => b.id)).toEqual(["fund", "spy", "equal_weight_screen", "screen_rules"]);
  });

  it("drops a sentence's opening words only when its heading already says them", () => {
    expect(afterTitle("Too early to tell: 5 matured decisions.", "Too early to tell")).toBe("5 matured decisions.");
    expect(afterTitle("Conviction is not a probability: the buckets show it.", "Conviction is not a probability")).toBe("The buckets show it.");
    expect(afterTitle("114 sessions had no new screen run.", "Screen runs carried forward")).toBe("114 sessions had no new screen run.");
  });

  it("formats by unit", () => {
    expect(scoreText({ value: 0.25, unit: "frac", definition: "" })).toBe(formatFrac(0.25));
    expect(scoreText({ value: 0.025, unit: "frac", definition: "" }, { gap: true })).toBe(formatPp(0.025));
    expect(scoreText({ value: 111.66, unit: "sessions", definition: "" })).toBe("111.66 sessions");
    expect(scoreText({ value: null, unit: "x", definition: "", note: { code: "INSUFFICIENT_HISTORY", message: "x" } })).toBeNull();
  });

  it("counts debates in the order they end, zeros left out, unknown keys in words", () => {
    expect(debateCounts({ withheld: 1, approved: 4, running: 0, some_new_state: 2 }).map((c) => `${c.n} ${c.word}`)).toEqual(["4 approved", "1 withheld", "2 some new state"]);
  });

  it("lays the books out on one scale, the last point at the right edge", () => {
    const c = chartLines(sc.books, 600, 220);
    expect(c.lines.map((l) => l.id)).toEqual(["fund", "spy", "equal_weight_screen", "screen_rules"]);
    expect(c.lines[0]!.d.startsWith("M0 ")).toBe(true);
    expect(c.lines[0]!.d).toMatch(/L600 [\d.]+$/);
    expect(c.lines[0]!.last?.value).toBe(sc.books.find((b) => b.id === "fund")!.points.at(-1)!.value);
    expect(chartLines([], 600, 220).lines).toEqual([]);
  });
});
