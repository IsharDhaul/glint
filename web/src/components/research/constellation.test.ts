import { describe, expect, it } from "vitest";
import { ARM, BOX, constellation, fieldDots, type FiscalYear, fiscalYears, hasGap, isDrawn, labelSpots, MAX_YEARS, runs, starPath, zeroLine } from "./constellation";

const fy = (period_end: string, value: number | null) => ({ basis: "fy" as const, period_end, value });
const ttm = (period_end: string, value: number | null) => ({ basis: "ttm" as const, period_end, value });
const year = (periodEnd: string, revenue: number | null, growth: number | null): FiscalYear => ({ periodEnd, revenue, growth });

describe("fiscal years from the API's history", () => {
  it("keeps fiscal-year points only, oldest first, with growth matched by period end", () => {
    const years = fiscalYears(
      [fy("2025-11-28", 300), ttm("2025-08-29", 290), fy("2023-12-01", 100), fy("2024-11-29", 200)],
      [fy("2025-11-28", 0.5), fy("2024-11-29", 1), ttm("2025-08-29", 0.4)],
    );
    expect(years).toEqual([year("2023-12-01", 100, null), year("2024-11-29", 200, 1), year("2025-11-28", 300, 0.5)]);
  });

  it("names a year by the day it ended and never by a made-up label: two ends in one calendar year stay two years", () => {
    // A 52-week filer: fiscal 2022 ends 2023-01-01 and fiscal 2023 ends 2023-12-31.
    const years = fiscalYears([fy("2022-01-02", 90), fy("2023-01-01", 100), fy("2023-12-31", 110), fy("2024-12-29", 120)], []);
    expect(years.map((y) => y.periodEnd)).toEqual(["2022-01-02", "2023-01-01", "2023-12-31", "2024-12-29"]);
    expect(new Set(years.map((y) => y.periodEnd)).size).toBe(4);
    expect(Object.keys(years[0]!)).toEqual(["periodEnd", "revenue", "growth"]);
  });

  it("keeps a year the build lists without a revenue figure, as null: a dash and a gap, never a fill", () => {
    const years = fiscalYears([fy("2023-12-01", 100), fy("2024-11-29", null), fy("2025-11-28", 300)], [fy("2025-11-28", 0.2)]);
    expect(years).toEqual([year("2023-12-01", 100, null), year("2024-11-29", null, null), year("2025-11-28", 300, 0.2)]);
  });

  it("gives null growth where the build has no figure, and never computes one", () => {
    const years = fiscalYears([fy("2024-11-29", 200), fy("2025-11-28", 300)], [fy("2025-11-28", null)]);
    expect(years.map((y) => y.growth)).toEqual([null, null]);
  });

  it("keeps the latest ten years", () => {
    const many = Array.from({ length: 13 }, (_, i) => fy(`${2010 + i}-12-31`, 100 + i));
    const years = fiscalYears(many, []);
    expect(years).toHaveLength(MAX_YEARS);
    expect(years[0]?.periodEnd).toBe("2013-12-31");
    expect(years.at(-1)?.periodEnd).toBe("2022-12-31");
  });
});

describe("the constellation's scales and placement", () => {
  const years = [year("2022-12-31", 100, null), year("2023-12-31", 200, 1), year("2024-12-31", 300, 0.5), year("2025-12-31", 400, 0.25)];
  const stars = constellation(years);
  const floor = BOX.height - BOX.bottom;

  it("one star per fiscal year, left to right, evenly spaced inside the box", () => {
    expect(stars.map((s) => s.periodEnd)).toEqual(years.map((y) => y.periodEnd));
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
    expect(zeroLine(stars)).toBeNull(); // zero is the floor: no line needed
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

  it("only the last year with a figure is the latest", () => {
    expect(stars.map((s) => s.latest)).toEqual([false, false, false, true]);
    const trailingGap = constellation([year("2023-12-31", 100, null), year("2024-12-31", 200, 1), year("2025-12-31", null, null)]);
    expect(trailingGap.map((s) => s.latest)).toEqual([false, true, false]);
  });

  it("every star sits inside the box with room for its arm", () => {
    for (const s of stars.filter(isDrawn)) {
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

  it("a negative year stretches the scale below zero, and the zero line says where zero is", () => {
    const s = constellation([year("2023-12-31", -100, null), year("2024-12-31", 100, null), year("2025-12-31", 300, null)]);
    const zero = zeroLine(s)!;
    expect(s[0]?.y).toBeCloseTo(floor); // the negative year is the lowest thing drawn
    expect(s[2]?.y).toBeCloseTo(BOX.top);
    expect(zero).toBeCloseTo(floor - (floor - BOX.top) / 4); // zero is a quarter of the way up from −100 to 300
    // Above the zero line, height is still in proportion: 100 is a third of the way from zero to 300.
    expect(zero - s[1]!.y!).toBeCloseTo((zero - BOX.top) / 3);
  });
});

describe("gaps: a year with no figure, or a year the build skips", () => {
  it("a year without revenue keeps its place, has no star, and breaks the line", () => {
    const s = constellation([year("2022-12-31", 100, null), year("2023-12-31", 200, 1), year("2024-12-31", null, null), year("2025-12-31", 400, null)]);
    expect(s[2]?.y).toBeNull();
    // The year after the gap is still three places from the first: the missing year is not squeezed out.
    expect(s[3]!.x - s[0]!.x).toBeCloseTo(3 * (s[1]!.x - s[0]!.x));
    expect(runs(s).map((r) => r.map((x) => x.periodEnd))).toEqual([["2022-12-31", "2023-12-31"], ["2025-12-31"]]);
    expect(hasGap(s)).toBe(true);
  });

  it("a year the build skips altogether breaks the line too: no slope is drawn across it", () => {
    const s = constellation([year("2021-12-31", 100, null), year("2022-12-31", 150, 0.5), year("2024-12-31", 300, null), year("2025-12-31", 330, 0.1)]);
    expect(runs(s).map((r) => r.map((x) => x.periodEnd))).toEqual([
      ["2021-12-31", "2022-12-31"],
      ["2024-12-31", "2025-12-31"],
    ]);
    expect(hasGap(s)).toBe(true);
  });

  it("consecutive years are one unbroken line, a 53-week year included", () => {
    const s = constellation([year("2022-01-02", 90, null), year("2023-01-01", 100, 0.11), year("2023-12-31", 110, 0.1), year("2025-01-04", 120, 0.09)]);
    expect(runs(s)).toHaveLength(1);
    expect(hasGap(s)).toBe(false);
  });
});

describe("where the two date labels go", () => {
  const top = (s: { y: number | null; arm: number }) => s.y! - s.arm;
  const bottom = (s: { y: number | null; arm: number }) => s.y! + s.arm;

  it("the latest date sits above its star and the oldest under its star", () => {
    const s = constellation([year("2023-12-31", 100, null), year("2024-12-31", 200, 1), year("2025-12-31", 400, 1)]);
    const spots = labelSpots(s)!;
    expect(spots.last.anchor).toBe("end");
    expect(spots.last.y).toBeLessThan(top(s[2]!));
    expect(spots.first.anchor).toBe("start");
    expect(spots.first.y).toBeGreaterThan(bottom(s[0]!));
  });

  it("when the last year fell, the latest date clears the higher stars its text runs across", () => {
    const years = Array.from({ length: 10 }, (_, i) => year(`${2016 + i}-12-31`, i === 9 ? 950 : 1000, i === 0 ? null : 0.01));
    const s = constellation(years);
    const spots = labelSpots(s)!;
    // The text runs left from the last star, over the two or three stars before it, which sit higher.
    for (const star of s.slice(-3)) expect(spots.last.y).toBeLessThan(top(star));
  });

  it("when revenue starts by falling, the oldest date clears the lower stars its text runs under", () => {
    const years = Array.from({ length: 10 }, (_, i) => year(`${2016 + i}-12-31`, i === 0 ? 1000 : 400 + i * 10, null));
    const s = constellation(years);
    const spots = labelSpots(s)!;
    for (const star of s.slice(0, 3)) expect(spots.first.y).toBeGreaterThan(bottom(star));
  });

  it("answers nothing when no year has a figure", () => {
    expect(labelSpots(constellation([year("2025-12-31", null, null)]))).toBeNull();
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
