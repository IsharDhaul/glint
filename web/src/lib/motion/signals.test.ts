import { describe, expect, it } from "vitest";
import { toPageBox, toViewBox, translateY, type Box } from "@/lib/motion/boxes";
import { actProgress, createSignalStore, MAX_VELOCITY, pageProgress, pointerFraction, settleSignals, stepSignals } from "@/lib/motion/signals";

const store = () => Object.assign(createSignalStore(), { viewW: 1440, viewH: 900, pageH: 6000 });

describe("pointer", () => {
  it("is a fraction of the window, -0.5 to 0.5", () => {
    const s = Object.assign(store(), { pointerOn: true, pointerX: 1440, pointerY: 0 });
    expect(pointerFraction(s)).toEqual([0.5, -0.5]);
    expect(pointerFraction({ ...s, pointerX: 720, pointerY: 450 })).toEqual([0, 0]);
    expect(pointerFraction({ ...s, pointerX: 9999, pointerY: -50 })).toEqual([0.5, -0.5]);
  });

  it("is 0 with no pointer (touch, keyboard), and when follow is off", () => {
    const s = Object.assign(store(), { pointerX: 1440, pointerY: 900 });
    expect(pointerFraction(s)).toEqual([0, 0]);
    expect(pointerFraction({ ...s, pointerOn: true, follow: false })).toEqual([0, 0]);
  });
});

describe("progress", () => {
  it("page progress runs 0 to 1 over the scrollable height; a page that cannot scroll is at 0", () => {
    expect(pageProgress(0, 6000, 900)).toBe(0);
    expect(pageProgress(2550, 6000, 900)).toBe(0.5);
    expect(pageProgress(5100, 6000, 900)).toBe(1);
    expect(pageProgress(9999, 6000, 900)).toBe(1);
    expect(pageProgress(10, 900, 900)).toBe(0);
  });

  it("act progress runs 0 to 1 across the act and holds outside it", () => {
    const act = { id: "a", start: 1000, end: 3000 };
    expect(actProgress(act, 0)).toBe(0);
    expect(actProgress(act, 1500)).toBe(0.25);
    expect(actProgress(act, 3000)).toBe(1);
    expect(actProgress(act, 5000)).toBe(1);
  });

  it("scrolling back gives the same progress as scrolling forward (scrubbed, not triggered)", () => {
    const act = { id: "a", start: 1000, end: 3000 };
    const down = [1200, 1800, 2600].map((y) => actProgress(act, y));
    const up = [2600, 1800, 1200].map((y) => actProgress(act, y)).reverse();
    expect(up).toEqual(down);
  });
});

describe("one frame of smoothing", () => {
  it("scroll follows through the scroll spring and comes to rest on the raw value", () => {
    const s = store();
    s.scrollY = 800;
    stepSignals(s, 1 / 60);
    expect(s.scroll.x).toBeGreaterThan(0);
    expect(s.scroll.x).toBeLessThan(800);
    let moving = true;
    for (let i = 0; i < 300 && moving; i++) moving = stepSignals(s, 1 / 60);
    expect(moving).toBe(false);
    expect(s.scroll.x).toBe(800);
    expect(s.velocity).toBe(0);
  });

  it("velocity is low-passed and clamped to ±1200 px a second", () => {
    const s = store();
    for (let i = 0; i < 60; i++) {
      s.scrollY += 200; // 12,000 px a second
      stepSignals(s, 1 / 60);
    }
    expect(s.velocity).toBeLessThanOrEqual(MAX_VELOCITY);
    expect(s.velocity).toBeGreaterThan(MAX_VELOCITY * 0.95);
    for (let i = 0; i < 60; i++) {
      s.scrollY -= 200;
      stepSignals(s, 1 / 60);
    }
    expect(s.velocity).toBeGreaterThanOrEqual(-MAX_VELOCITY);
    expect(s.velocity).toBeLessThan(-MAX_VELOCITY * 0.95);
  });

  it("the lean lags the pointer and never passes it", () => {
    const s = Object.assign(store(), { pointerOn: true, pointerX: 1440, pointerY: 450 });
    stepSignals(s, 1 / 60);
    expect(s.leanX.x).toBeGreaterThan(0);
    expect(s.leanX.x).toBeLessThan(0.05); // one frame in: no snap
    let max = 0;
    for (let i = 0; i < 600; i++) {
      stepSignals(s, 1 / 60);
      max = Math.max(max, s.leanX.x);
    }
    expect(max).toBe(0.5);
    expect(s.leanY.x).toBe(0);
  });

  it("the lean returns to 0 when the pointer leaves", () => {
    const s = Object.assign(store(), { pointerOn: true, pointerX: 0, pointerY: 0 });
    for (let i = 0; i < 600; i++) stepSignals(s, 1 / 60);
    expect(s.leanX.x).toBe(-0.5);
    s.pointerOn = false;
    for (let i = 0; i < 600; i++) stepSignals(s, 1 / 60);
    expect([s.leanX.x, s.leanY.x]).toEqual([0, 0]);
  });

  it("settling puts every smoothed value on its target at once", () => {
    const s = Object.assign(store(), { scrollY: 2000, pointerOn: true, pointerX: 1440, pointerY: 900 });
    settleSignals(s);
    expect([s.scroll.x, s.leanX.x, s.leanY.x, s.velocity]).toEqual([2000, 0.5, 0.5, 0]);
    settleSignals(s, false); // reduced motion: no lean
    expect([s.leanX.x, s.leanY.x]).toEqual([0, 0]);
    expect(stepSignals(s, 1 / 60)).toBe(true); // the pointer is still there, so the lean starts again
  });
});

describe("cached boxes", () => {
  it("a <Reveal>'s rise is read from its computed translate, so it can be taken out of a measurement", () => {
    expect(translateY("none")).toBe(0);
    expect(translateY("0px 11px")).toBe(11);
    expect(translateY("0px 22px")).toBe(22);
    expect(translateY("0px")).toBe(0);
    expect(translateY("12px")).toBe(0); // one value is x only
    expect(translateY("0px -3.5px 0px")).toBe(-3.5);
    expect(translateY("")).toBe(0);
    expect(translateY(undefined)).toBe(0);
  });

  it("a client rect becomes a page box at the scroll position it was measured at, and back", () => {
    const page: Box = { x: 0, y: 0, w: 0, h: 0 };
    toPageBox({ left: 100, top: -250, width: 600, height: 400 }, 0, 1000, page);
    expect(page).toEqual({ x: 100, y: 750, w: 600, h: 400 });
    const view: Box = { x: 0, y: 0, w: 0, h: 0 };
    expect(toViewBox(page, 1000, view)).toEqual({ x: 100, y: -250, w: 600, h: 400 });
    expect(toViewBox(page, 500, view)).toEqual({ x: 100, y: 250, w: 600, h: 400 });
  });
});
