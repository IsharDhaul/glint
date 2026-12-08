import { describe, expect, it } from "vitest";
import { bezierAt, lowPass, settleSpring, stepSpring, tweenAt, type SpringState } from "@/lib/motion/spring";
import { CURVE, SPRING, type SpringToken } from "@/lib/motion/tokens";

/** Run a spring from 0 toward 1 at `hz` for `secs`; returns the path. */
function run(k: SpringToken, hz: number, secs: number): number[] {
  const s: SpringState = { x: 0, v: 0 };
  const path: number[] = [];
  for (let i = 0; i < hz * secs; i++) {
    stepSpring(s, 1, k, 1 / hz);
    path.push(s.x);
  }
  return path;
}

describe("spring step", () => {
  it.each(Object.entries(SPRING))("%s converges on its target and comes to rest", (_name, k) => {
    const s: SpringState = { x: 0, v: 0 };
    let moving = true;
    let frames = 0;
    while (moving && frames < 60 * 10) {
      moving = stepSpring(s, 1, k, 1 / 60);
      frames++;
    }
    expect(moving).toBe(false);
    expect(s).toEqual({ x: 1, v: 0 });
    expect(frames).toBeLessThan(60 * 3); // every token settles inside three seconds
  });

  it("follow and scroll never overshoot (MOTION.md §2: no overshoot; tight)", () => {
    expect(Math.max(...run(SPRING.follow, 60, 4))).toBeLessThanOrEqual(1);
    expect(Math.max(...run(SPRING.scroll, 60, 4))).toBeLessThanOrEqual(1);
  });

  it("lift overshoots by about 3%", () => {
    const peak = Math.max(...run(SPRING.lift, 240, 2));
    expect(peak).toBeGreaterThan(1.02);
    expect(peak).toBeLessThan(1.04);
  });

  it("follow lags by about a third of a second (MOTION.md §6)", () => {
    // The time to cover 63% of a step: the spring's lag behind a moving cursor.
    const path = run(SPRING.follow, 240, 2);
    const lag = path.findIndex((x) => x >= 0.632) / 240;
    expect(lag).toBeGreaterThan(0.25);
    expect(lag).toBeLessThan(0.45);
  });

  it("lands on the same curve at 60 Hz and 120 Hz", () => {
    const at60 = run(SPRING.follow, 60, 1);
    const at120 = run(SPRING.follow, 120, 1);
    for (const i of [5, 15, 30, 59]) expect(at120[i * 2 + 1]).toBeCloseTo(at60[i]!, 3);
  });

  it("a long frame is a pause, not a jump: dt is capped and the step stays stable", () => {
    const s: SpringState = { x: 0, v: 0 };
    stepSpring(s, 1, SPRING.lift, 5);
    expect(s.x).toBeGreaterThan(0);
    expect(s.x).toBeLessThan(1.04);
  });

  it("settleSpring puts it at rest on the target", () => {
    const s: SpringState = { x: 3, v: -40 };
    settleSpring(s, 7);
    expect(s).toEqual({ x: 7, v: 0 });
    expect(stepSpring(s, 7, SPRING.follow, 1 / 60)).toBe(false);
  });
});

describe("low-pass", () => {
  it("moves toward the raw value by the same amount whatever the frame rate", () => {
    let a = 0;
    for (let i = 0; i < 60; i++) a = lowPass(a, 1000, 1 / 60, 0.12);
    let b = 0;
    for (let i = 0; i < 120; i++) b = lowPass(b, 1000, 1 / 120, 0.12);
    expect(a).toBeCloseTo(b, 6);
    expect(a).toBeGreaterThan(999);
  });

  it("holds when no time has passed", () => {
    expect(lowPass(5, 100, 0, 0.12)).toBe(5);
  });
});

describe("curves", () => {
  it("start at 0 and end at 1", () => {
    for (const curve of Object.values(CURVE)) {
      expect(bezierAt(curve, 0)).toBe(0);
      expect(bezierAt(curve, 1)).toBe(1);
    }
  });

  it("enter decelerates, exit accelerates, standard is in between", () => {
    expect(bezierAt(CURVE.enter, 0.25)).toBeGreaterThan(0.7);
    expect(bezierAt(CURVE.exit, 0.75)).toBeLessThan(0.5); // still behind the diagonal three quarters in
    expect(bezierAt(CURVE.standard, 0.5)).toBeGreaterThan(0.7);
  });

  it("are monotonic", () => {
    for (const curve of Object.values(CURVE)) {
      let prev = 0;
      for (let i = 1; i <= 100; i++) {
        const y = bezierAt(curve, i / 100);
        expect(y).toBeGreaterThanOrEqual(prev - 1e-6);
        prev = y;
      }
    }
  });

  it("a tween holds its ends", () => {
    const tw = { from: 10, to: 34, at: 2, dur: 0.4 };
    expect(tweenAt(tw, CURVE.standard, 1)).toBe(10);
    expect(tweenAt(tw, CURVE.standard, 2.4)).toBe(34);
    expect(tweenAt(tw, CURVE.standard, 9)).toBe(34);
    expect(tweenAt(tw, CURVE.standard, 2.2)).toBeGreaterThan(22);
    expect(tweenAt({ ...tw, dur: 0 }, CURVE.standard, 0)).toBe(34);
  });
});
