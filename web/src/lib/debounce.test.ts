import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createDebouncer } from "./debounce";

describe("createDebouncer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("settles once, on the last value, after the quiet", () => {
    const seen: number[] = [];
    const d = createDebouncer<number>(350, (v) => seen.push(v));
    d.push(1);
    vi.advanceTimersByTime(100); // a drag: a value every 100 ms
    d.push(2);
    vi.advanceTimersByTime(100);
    d.push(3);
    expect(seen).toEqual([]);
    vi.advanceTimersByTime(349);
    expect(seen).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(seen).toEqual([3]);
  });

  it("settles again for a later, separate move", () => {
    const seen: string[] = [];
    const d = createDebouncer<string>(350, (v) => seen.push(v));
    d.push("a");
    vi.advanceTimersByTime(400);
    d.push("b");
    vi.advanceTimersByTime(400);
    expect(seen).toEqual(["a", "b"]);
  });

  it("flush settles now and drops the pending value", () => {
    const seen: string[] = [];
    const d = createDebouncer<string>(350, (v) => seen.push(v));
    d.push("moving");
    d.flush("reset");
    vi.advanceTimersByTime(1000);
    expect(seen).toEqual(["reset"]);
  });

  it("cancel drops the pending value (the page was left)", () => {
    const seen: string[] = [];
    const d = createDebouncer<string>(350, (v) => seen.push(v));
    d.push("x");
    d.cancel();
    vi.advanceTimersByTime(1000);
    expect(seen).toEqual([]);
  });
});
