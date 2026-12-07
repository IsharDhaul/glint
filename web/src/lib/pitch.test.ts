import { describe, expect, it } from "vitest";
import mock from "../../mocks/pitch.json";
import research from "../../mocks/research.json";
import { otherSide, type Pitch, type PitchSummary, sizingLines, slide, slideCount, SLIDE_FIGURES } from "./pitch";
import type { Report } from "./research";

const long = (mock.pitches["mock-pitch-long"] as unknown as { pitch: Pitch }).pitch;
const short = (mock.pitches["mock-pitch-short"] as unknown as { pitch: Pitch }).pitch;
const report = (Object.values(research).find((r) => (r as { report: Report | null }).report?.id === long.report_id) as unknown as { report: Report }).report;
const list = mock.list.pitches as unknown as PitchSummary[];

describe("pitch helpers", () => {
  it("a slide shows only its report's claims, at most six, and counts the rest", () => {
    const ids = new Set(report.claims.map((c) => c.id));
    for (const section of long.sections) {
      const s = slide(section, report);
      expect(s.shown.length).toBeLessThanOrEqual(SLIDE_FIGURES);
      expect(s.shown.every((c) => ids.has(c.id) && section.claim_ids.includes(c.id))).toBe(true);
      expect(s.shown.length + s.more).toBe(section.claim_ids.length);
    }
  });

  it("history is one figure per metric, the latest year", () => {
    const s = slide(long.sections.find((x) => x.key === "variant_view")!, report);
    const history = s.shown.filter((c) => c.key.startsWith("history."));
    const metrics = history.map((c) => c.key.split(".")[1]);
    expect(new Set(metrics).size).toBe(metrics.length);
    for (const c of history) {
      const same = report.claims.filter((x) => x.key.startsWith(`history.${c.key.split(".")[1]}.`));
      expect(same.every((x) => (x.period_end ?? "") <= (c.period_end ?? ""))).toBe(true);
    }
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
    const by = (key: string) => slideCount(slide(long.sections.find((x) => x.key === key)!, report));
    expect(by("sizing")).toBe("From the mandate");
    expect(by("catalysts")).toBe("No figures");
    expect(by("thesis")).toBe("6 figures");
  });
});
