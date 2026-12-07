import { describe, expect, it } from "vitest";
import mock from "../../mocks/filing_text.json";
import {
  type FilingText,
  keywordSplit,
  marked,
  nullReasonText,
  riskGroups,
  sectionSizes,
  sectionTitle,
} from "./filing";

const f = (mock as unknown as Record<string, { filing: FilingText }>).AAPL!
  .filing;

describe("annual report helpers", () => {
  it("marks the percentages inside a customer sentence, and the runs rebuild the sentence", () => {
    const c = f.customers![0]!;
    const runs = marked(c.excerpt, c.percents);
    expect(runs.map((r) => r.text).join("")).toBe(c.excerpt.text);
    expect(runs.filter((r) => r.mark).map((r) => r.text)).toEqual(
      c.percents.map((p) => p.text),
    );
    // A phrase from another document, or outside the sentence, is left unmarked.
    expect(
      marked(c.excerpt, [{ ...c.percents[0]!, document: "other.htm" }]).every(
        (r) => !r.mark,
      ),
    ).toBe(true);
    expect(
      marked(c.excerpt, [
        { ...c.percents[0]!, start: c.excerpt.end + 5, end: c.excerpt.end + 8 },
      ]).every((r) => !r.mark),
    ).toBe(true);
  });

  it("marks the date inside an expiry sentence", () => {
    const e = f.expiries![0]!;
    expect(marked(e.excerpt, [e.date]).find((r) => r.mark)!.text).toBe(
      e.date.text,
    );
  });

  it("groups risks under the filing's own group headings, losing none", () => {
    const groups = riskGroups(f.risk_headings);
    expect(groups[0]!.title).toBe("Macroeconomic and Industry Risks");
    expect(
      groups.reduce((n, g) => n + g.risks.length + (g.title ? 1 : 0), 0),
    ).toBe(f.risk_headings.length);
    expect(
      riskGroups([{ level: 2, excerpt: f.risk_headings[1]!.excerpt }]),
    ).toEqual([{ title: null, risks: [f.risk_headings[1]!.excerpt.text] }]);
  });

  it("sizes sections against the longest and names them by key", () => {
    const sizes = sectionSizes(f);
    expect(sizes).toHaveLength(f.sections.length);
    expect(Math.max(...sizes.map((s) => s.share))).toBe(1);
    expect(sizes.find((s) => s.share === 1)!.section.key).toBe("1A");
    expect(sectionTitle(f, "1A")).toBe("Item 1A. Risk Factors");
    expect(sectionTitle(f, "ZZ")).toBe("ZZ");
    expect(sectionTitle(f, null)).toBe("Outside the numbered sections");
  });

  it("splits keywords into found (most first) and searched-for-but-absent", () => {
    const { found, absent } = keywordSplit(f);
    expect(found.length + absent.length).toBe(f.keywords!.length);
    expect(found.map((k) => k.total)).toEqual(
      [...found.map((k) => k.total)].sort((a, b) => b - a),
    );
    expect(absent).toContain("going concern");
    expect(nullReasonText("too_long")).toMatch(/too long/);
    expect(nullReasonText(null)).toBe("Not found in this filing.");
  });
});
