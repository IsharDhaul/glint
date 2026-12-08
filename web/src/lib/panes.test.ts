import { describe, expect, it } from "vitest";
import { barOnOrAfter, type HistoryPoint, nextStop, paneSeries, readingAt, stepStops } from "./panes";

const pt = (basis: "fy" | "ttm", period_end: string, value: number | null): HistoryPoint => ({ basis, period_end, value });
const ttm = [pt("ttm", "2025-03-31", 10), pt("ttm", "2025-06-30", 12), pt("ttm", "2025-09-30", 15), pt("fy", "2024-12-31", 8)];

describe("paneSeries", () => {
  it("takes the TTM points, oldest first, when there are any", () => {
    const s = paneSeries("revenue_ttm", [...ttm].reverse());
    expect(s.basis).toBe("ttm");
    expect(s.points.map((p) => p.time)).toEqual(["2025-03-31", "2025-06-30", "2025-09-30"]);
  });
  it("falls back to fiscal years when there is no TTM, and says so", () => {
    const s = paneSeries("roic", [pt("fy", "2023-12-31", 0.1), pt("fy", "2024-12-31", 0.2)]);
    expect(s.basis).toBe("fy");
    expect(s.points).toHaveLength(2);
  });
  it("is empty, with no basis, when the build keeps nothing", () => expect(paneSeries("pe_ttm", [])).toEqual({ metric: "pe_ttm", basis: null, points: [] }));
});

describe("readingAt: the latest period that ended on or before the date, with its period end", () => {
  const s = paneSeries("revenue_ttm", ttm);
  it("reads the period ending exactly on the date", () => expect(readingAt(s, "2025-06-30", "Revenue", null)).toEqual({ state: "value", value: 12, periodEnd: "2025-06-30", basis: "ttm" }));
  it("reads the earlier period between two period ends, and names it (no value from the future)", () => expect(readingAt(s, "2025-08-15", "Revenue", null)).toMatchObject({ state: "value", value: 12, periodEnd: "2025-06-30" }));
  it("reads the newest period with no date", () => expect(readingAt(s, null, "Revenue", null)).toMatchObject({ value: 15, periodEnd: "2025-09-30" }));
  it("says nothing had ended before the first period", () => {
    const r = readingAt(s, "2025-01-15", "Revenue", null);
    expect(r).toMatchObject({ state: "missing", periodEnd: null });
    expect((r as { reason: string }).reason).toContain("the first ended 2025-03-31");
  });
  it("is missing with a reason when the build kept the period but not its value", () => {
    const r = readingAt(paneSeries("roic", [pt("ttm", "2025-03-31", null)]), null, "ROIC", null);
    expect(r).toMatchObject({ state: "missing", periodEnd: "2025-03-31" });
    expect((r as { reason: string }).reason).toContain("no value of ROIC for the period that ended 2025-03-31");
  });
  it("says there is no history, adding the build's own note on the current value", () => {
    const r = readingAt(paneSeries("pe_ttm", []), "2025-06-30", "P/E", "Net income is negative: not meaningful.");
    expect(r).toMatchObject({ state: "missing", periodEnd: null });
    expect((r as { reason: string }).reason).toBe("This build keeps no history of P/E for this company. The build's note on the current value: Net income is negative: not meaningful.");
  });
});

describe("stepping with the keyboard", () => {
  const panes = [paneSeries("revenue_ttm", ttm), paneSeries("roic", [pt("ttm", "2025-06-30", 1), pt("ttm", "2025-12-31", 2)])];
  it("stops at every period end inside the price window, once", () => expect(stepStops(panes, "2025-04-01", "2025-12-31")).toEqual(["2025-06-30", "2025-09-30", "2025-12-31"]));
  it("has no stops without bars", () => expect(stepStops(panes, undefined, undefined)).toEqual([]));
  const stops = ["2025-06-30", "2025-09-30", "2025-12-31"];
  it("moves one stop and stays at the ends", () => {
    expect(nextStop(stops, "2025-06-30", 1)).toBe("2025-09-30");
    expect(nextStop(stops, "2025-09-30", -1)).toBe("2025-06-30");
    expect(nextStop(stops, "2025-06-30", -1)).toBe("2025-06-30");
    expect(nextStop(stops, "2025-12-31", 1)).toBe("2025-12-31");
  });
  it("from the latest, Left goes one before the newest and Right selects the newest", () => {
    expect(nextStop(stops, null, -1)).toBe("2025-09-30");
    expect(nextStop(stops, null, 1)).toBe("2025-12-31");
    expect(nextStop(["2025-12-31"], null, -1)).toBe("2025-12-31"); // only one stop: nothing earlier
    expect(nextStop([], null, 1)).toBeNull();
  });
  it("puts a weekend period end on the next session's bar", () => {
    const bars = [{ date: "2025-06-27" }, { date: "2025-06-30" }, { date: "2025-07-01" }];
    expect(barOnOrAfter(bars, "2025-06-28")).toEqual({ date: "2025-06-30" });
    expect(barOnOrAfter(bars, "2025-08-01")).toEqual({ date: "2025-07-01" });
  });
});
