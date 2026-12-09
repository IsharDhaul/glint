import { describe, expect, it } from "vitest";
import { tickText } from "./axis";

describe("time-axis labels", () => {
  it("a year tick is the year and a month tick is the month", () => {
    expect(tickText("2026-01-02", "year")).toBe("2026");
    expect(tickText("2025-06-02", "month")).toBe("Jun");
  });

  it("a day inside a month carries its month, never a bare number", () => {
    expect(tickText("2025-07-02", "day")).toBe("2 Jul");
    expect(tickText({ year: 2025, month: 9, day: 30 }, "day")).toBe("30 Sep");
  });

  it("stays within the chart's eight characters", () => {
    for (let month = 1; month <= 12; month++) expect(tickText({ year: 2025, month, day: 28 }, "day")!.length).toBeLessThanOrEqual(8);
  });

  it("answers nothing for a time that is not a calendar day, so the chart's own label is used", () => {
    expect(tickText(1767312000, "day")).toBeNull();
    expect(tickText("not a date", "month")).toBeNull();
    expect(tickText({ year: 2025, month: 13, day: 1 }, "month")).toBeNull();
  });
});
