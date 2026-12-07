import { describe, expect, it } from "vitest";
import mock from "../../mocks/pitch.json";
import research from "../../mocks/research.json";
import { deck, otherSide, type Pitch, type PitchSummary, sizingLines, slideCount, SLIDE_TILES } from "./pitch";
import type { Report } from "./research";

const long = (mock.pitches["mock-pitch-long"] as unknown as { pitch: Pitch }).pitch;
const short = (mock.pitches["mock-pitch-short"] as unknown as { pitch: Pitch }).pitch;
const report = (Object.values(research).find((r) => (r as { report: Report | null }).report?.id === long.report_id) as unknown as { report: Report }).report;
const list = mock.list.pitches as unknown as PitchSummary[];
const { slides, unwritten } = deck(long, report);
const by = (key: string) => slides.find((s) => s.key === key)!;

describe("pitch helpers", () => {
  it("the deck is a cover, then every section with something to show; the rest are named, not drawn", () => {
    expect(slides.map((s) => s.key)).toEqual(["cover", "thesis", "variant_view", "valuation", "risks", "sizing"]);
    expect(unwritten.map((s) => s.title)).toEqual(["Catalysts", "What would change our mind"]);
    expect(by("cover").title).toBe("Long SYN0001");
    expect(by("cover").tiles.map((c) => c.key)).toEqual(["metric.price", "metric.market_cap", "metric.pe_ttm"]);
  });

  it("a slide shows only its section's claims, and counts the ones it leaves to the report", () => {
    const ids = new Set(report.claims.map((c) => c.id));
    for (const s of slides.filter((x) => x.section)) {
      expect(s.tiles.length).toBeLessThanOrEqual(SLIDE_TILES);
      expect(s.shown.every((c) => ids.has(c.id) && s.section!.claim_ids.includes(c.id))).toBe(true);
      expect(new Set(s.shown.map((c) => c.id)).size).toBe(s.shown.length);
      expect(s.shown.length + s.more).toBe(s.section!.claim_ids.length);
    }
  });

  it("the thesis has revenue by fiscal year, oldest first, beside its tiles", () => {
    const s = by("thesis");
    expect(s.subtitle).toBe("Growth, margins and returns");
    expect(s.bars.length).toBeGreaterThanOrEqual(2);
    expect(s.bars.every((c) => c.key.startsWith("history.revenue_ttm."))).toBe(true);
    expect(s.bars.map((c) => c.period_end)).toEqual([...s.bars.map((c) => c.period_end)].sort());
    expect(s.tiles.every((c) => c.key.startsWith("metric."))).toBe(true);
  });

  it("the variant view lines the company up against its peers' median", () => {
    const rows = by("variant_view").comps;
    expect(rows.length).toBeGreaterThan(0);
    for (const r of rows) {
      expect(r.company.key).toBe(`comps.${r.metric}.company`);
      if (r.median) expect(r.median.key).toBe(`comps.${r.metric}.median`);
      if (r.percentile) expect(r.percentile.key).toBe(`comps.${r.metric}.percentile`);
    }
  });

  it("valuation carries the DCF's rows and risks the flags' evidence", () => {
    expect(by("valuation").rows.every((c) => c.key.startsWith("dcf."))).toBe(true);
    expect(by("valuation").rows.length).toBeGreaterThan(0);
    expect(by("risks").rows.every((c) => c.key.startsWith("flag."))).toBe(true);
  });

  it("sizing is the checker's: a long has a size, a short can't be acted on, no fund says so", () => {
    expect(sizingLines(long)[0]).toBe("Largest size every limit allows: 15.0% of the fund.");
    expect(sizingLines(short)).toEqual(["The fund can't act on this pitch: mandate version 1 allows no shorts."]);
    expect(sizingLines({ sizing: null })[0]).toContain("no fund to size against");
  });

  it("finds the other side of the same report", () => {
    expect(otherSide(list, long)?.id).toBe("mock-pitch-short");
    expect(otherSide(list, short)?.id).toBe("mock-pitch-long");
    expect(otherSide(list, { report_id: "nope", direction: "long" })).toBeNull();
  });

  it("names what a slide holds", () => {
    expect(slideCount(by("cover"))).toBe("The call");
    expect(slideCount(by("sizing"))).toBe("From the mandate");
    expect(slideCount(by("thesis"))).toMatch(/^\d+ figures$/);
  });
});
