import { describe, expect, it } from "vitest";
import { ARM, BOX, constellation, fieldDots, type FiscalYear, fiscalYears, MAX_YEARS, starPath } from "./constellation";

const fy = (period_end: string, value: number | null) => ({ basis: "fy" as const, period_end, value });
const ttm = (period_end: string, value: number | null) => ({ basis: "ttm" as const, period_end, value });
const year = (periodEnd: string, revenue: number, growth: number | null): FiscalYear => ({ periodEnd, label: `FY${periodEnd.slice(0, 4)}`, revenue, growth });

describe("fiscal years from the API's history", () => {
  it("keeps fiscal-year points only, oldest first, with growth matched by period end", () => {
    const years = fiscalYears(
      [fy("2025-11-28", 300), ttm("2025-08-29", 290), fy("2023-12-01", 100), fy("2024-11-29", 200)],
      [fy("2025-11-28", 0.5), fy("2024-11-29", 1), ttm("2025-08-29", 0.4)],
    );
    expect(years).toEqual([year("2023-12-01", 100, null), year("2024-11-29", 200, 1), year("2025-11-28", 300, 0.5)]);
  });

  it("leaves out a year with no revenue figure and never fills it", () => {
    const years = fiscalYears([fy("2023-12-01", 100), fy("2024-11-29", null), fy("2025-11-28", 300)], []);
    expect(years.map((y) => y.label)).toEqual(["FY2023", "FY2025"]);
  });

  it("gives null growth where the build has no figure, and never computes one", () => {
    const years = fiscalYears([fy("2024-11-29", 200), fy("2025-11-28", 300)], [fy("2025-11-28", null)]);
    expect(years.map((y) => y.growth)).toEqual([null, null]);
  });

  it("keeps the latest ten years", () => {
    const many = Array.from({ length: 13 }, (_, i) => fy(`${2010 + i}-12-31`, 100 + i));
    const years = fiscalYears(many, []);
    expect(years).toHaveLength(MAX_YEARS);
    expect(years[0]?.label).toBe("FY2013");
    expect(years.at(-1)?.label).toBe("FY2022");
  });
});

describe("the constellation's scales and placement", () => {
  const years = [year("2022-12-31", 100, null), year("2023-12-31", 200, 1), year("2024-12-31", 300, 0.5), year("2025-12-31", 400, 0.25)];
  const stars = constellation(years);
  const floor = BOX.height - BOX.bottom;

  it("one star per fiscal year, left to right, evenly spaced inside the box", () => {
    expect(stars.map((s) => s.label)).toEqual(["FY2022", "FY2023", "FY2024", "FY2025"]);
    expect(stars[0]?.x).toBeCloseTo(BOX.left);
    expect(stars.at(-1)?.x).toBeCloseTo(BOX.width - BOX.right);
    const gaps = stars.slice(1).map((s, i) => s.x - (stars[i]?.x ?? 0));
    for (const g of gaps) expect(g).toBeCloseTo(gaps[0] ?? 0);
  });

  it("height is revenue, from zero: the largest year at the top, half the revenue at half the height", () => {
    expect(stars.at(-1)?.y).toBeCloseTo(BOX.top);
    expect(stars[1]?.y).toBeCloseTo(floor - (floor - BOX.top) / 2); // 200 of 400
    expect(stars[0]?.y).toBeCloseTo(floor - (floor - BOX.top) / 4); // 100 of 400
    // More revenue is never lower on the page.
    for (let i = 1; i < stars.length; i++) expect(stars[i]?.y ?? 0).toBeLessThan(stars[i - 1]?.y ?? 0);
  });

  it("a bigger star is a faster year: the fastest year takes the largest arm, in proportion from zero", () => {
    expect(stars[1]?.arm).toBeCloseTo(ARM.max); // +100%
    expect(stars[2]?.arm).toBeCloseTo(ARM.min + (ARM.max - ARM.min) / 2); // +50%
    expect(stars[3]?.arm).toBeCloseTo(ARM.min + (ARM.max - ARM.min) / 4); // +25%
  });

  it("a year that shrank, stood still or has no growth figure takes the smallest star", () => {
    const s = constellation([year("2022-12-31", 300, null), year("2023-12-31", 250, -0.17), year("2024-12-31", 250, 0), year("2025-12-31", 300, 0.2)]);
    expect(s.slice(0, 3).map((x) => x.arm)).toEqual([ARM.min, ARM.min, ARM.min]);
    expect(s[3]?.arm).toBeCloseTo(ARM.max);
  });

  it("with no year that grew, every star is the smallest", () => {
    const s = constellation([year("2024-12-31", 300, null), year("2025-12-31", 250, -0.17)]);
    expect(s.map((x) => x.arm)).toEqual([ARM.min, ARM.min]);
  });

  it("only the last year is the latest", () => {
    expect(stars.map((s) => s.latest)).toEqual([false, false, false, true]);
  });

  it("every star sits inside the box with room for its arm", () => {
    for (const s of stars) {
      expect(s.x - s.arm).toBeGreaterThanOrEqual(0);
      expect(s.x + s.arm).toBeLessThanOrEqual(BOX.width);
      expect(s.y - s.arm).toBeGreaterThanOrEqual(0);
      expect(s.y + s.arm).toBeLessThanOrEqual(BOX.height);
    }
  });

  it("carries the API's own values through unchanged", () => {
    expect(stars.map((s) => [s.revenue, s.growth])).toEqual(years.map((y) => [y.revenue, y.growth]));
  });

  it("places one year in the middle and no years nowhere", () => {
    expect(constellation([])).toEqual([]);
    const [only] = constellation([year("2025-12-31", 400, null)]);
    expect(only?.x).toBeCloseTo((BOX.left + BOX.width - BOX.right) / 2);
    expect(only?.latest).toBe(true);
  });

  it("keeps a loss-of-revenue year on the scale (a negative figure sits below zero's line)", () => {
    const s = constellation([year("2024-12-31", -100, null), year("2025-12-31", 300, null)]);
    expect(s[0]?.y).toBeCloseTo(floor);
    expect(s[1]?.y).toBeCloseTo(BOX.top);
  });
});

describe("the star shape and the field", () => {
  it("a star's four points are one arm from its centre", () => {
    expect(starPath(100, 50, 6)).toBe("M100 44Q101 49 106 50Q101 51 100 56Q99 51 94 50Q99 49 100 44Z");
  });

  it("the field is the same every time and stays inside the box", () => {
    const a = fieldDots(40, 62);
    expect(a).toEqual(fieldDots(40, 62));
    expect(a).not.toEqual(fieldDots(40, 63));
    for (const d of a) {
      expect(d.x).toBeGreaterThanOrEqual(0);
      expect(d.x).toBeLessThanOrEqual(BOX.width);
      expect(d.y).toBeGreaterThanOrEqual(0);
      expect(d.y).toBeLessThanOrEqual(BOX.height);
      expect(d.opacity).toBeLessThan(0.6);
    }
  });
});
