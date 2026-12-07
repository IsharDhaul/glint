import { describe, expect, it } from "vitest";
import sample from "../../mocks/saved.json";
import metrics from "../../mocks/metrics.json";
import { change, type Diff, filterLine, reason, reasons, type Run, type SavedScreen, trail } from "./saved";
import { metricMap } from "./screen/describe";
import type { MetricDefinition, Screen } from "./screen/types";

const defs = metricMap(metrics.metrics as unknown as MetricDefinition[]);
const screens = sample.screens.screens as unknown as SavedScreen[];
const runsOf = (id: string) => (sample.runs as unknown as Record<string, { runs: Run[] }>)[id]!.runs;
const diffOf = (id: string) => (sample.diffs as unknown as Record<string, { diff: Diff }>)[id]!.diff;

describe("saved screens", () => {
  it("the trail compares each run with the one before; the oldest is the first run", () => {
    for (const s of screens) {
      const steps = trail(runsOf(s.id));
      expect(steps).toHaveLength(4);
      expect(steps.at(-1)).toMatchObject({ first: true, joined: [], left: [] });
      for (const [i, step] of steps.slice(0, -1).entries()) {
        const before = runsOf(s.id)[i + 1]!;
        expect(step.run.total - before.total).toBe(step.joined.length - step.left.length);
        expect(step.joined.every((t) => step.run.tickers.includes(t) && !before.tickers.includes(t))).toBe(true);
        expect(step.left.every((t) => before.tickers.includes(t) && !step.run.tickers.includes(t))).toBe(true);
      }
    }
  });

  it("the trail's newest step agrees with the engine's diff", () => {
    for (const s of screens) {
      const [latest] = trail(runsOf(s.id));
      const diff = diffOf(s.id);
      expect(new Set(latest!.joined)).toEqual(new Set(diff.entered.map((e) => e.ticker)));
      expect(new Set(latest!.left)).toEqual(new Set(diff.left.map((e) => e.ticker)));
      expect(change(runsOf(s.id))).toEqual({ joined: diff.entered.length, left: diff.left.length });
    }
  });

  it("one run has nothing to compare with", () => {
    expect(change(runsOf(screens[0]!.id).slice(0, 1))).toBeNull();
    expect(change([])).toBeNull();
  });

  it("says a screen's filters in a line", () => {
    expect(filterLine(screens[0]!.screen as Screen, defs)).toContain("ROIC ≥ 15.0%");
    expect(filterLine({ dsl_version: 1 } as Screen, defs)).toBe("No filters: the whole universe");
  });

  it("gives the reason from the filter the engine names, with both values", () => {
    const diff = diffOf(screens[0]!.id);
    const left = diff.left[0]!;
    const text = reason(left, "left", defs);
    expect(text.startsWith(`${left.ticker} left: `)).toBe(true);
    expect(text).toContain(" went from ");
    expect(text).toContain(`The filter is ${left.changes[0]!.label}.`);
    expect(reasons(diff, defs)).toHaveLength(diff.entered.length + diff.left.length);
  });

  it("falls back to the engine's note when no filter is named", () => {
    expect(reason({ cik: "1", ticker: "ABC", name: "Abc", cause: "universe", changes: [], note: "Not in this build's universe." }, "left", defs)).toBe("ABC left: Not in this build's universe.");
  });
});
