import { describe, expect, it } from "vitest";
import { TILT, shift, tiltLimit, tiltToward } from "./tilt";

describe("tilt", () => {
  it("nothing moves untilted", () => {
    expect(shift(300, 0)).toBeCloseTo(0, 9);
  });

  it("a small exhibit turns the full 4°", () => {
    expect(tiltLimit(200)).toBe(TILT.maxDeg);
    expect(shift(100, TILT.maxDeg)).toBeLessThanOrEqual(TILT.guardPx);
  });

  it("a wide exhibit turns less, so no text moves more than 3 px", () => {
    for (const size of [480, 600, 760, 1000]) {
      const deg = tiltLimit(size);
      expect(deg).toBeLessThan(TILT.maxDeg);
      expect(deg).toBeGreaterThan(0.5);
      expect(shift(size / 2, deg)).toBeLessThanOrEqual(TILT.guardPx + 1e-6);
      // and it is the largest such angle, to a hundredth of a degree
      expect(shift(size / 2, deg + 0.01)).toBeGreaterThan(TILT.guardPx);
    }
  });

  it("the edge under the pointer goes back; the centre is flat", () => {
    expect(tiltToward(300, 200, 600, 400)).toEqual({ rotateX: 0, rotateY: 0 });
    const topRight = tiltToward(600, 0, 600, 400);
    expect(topRight.rotateY).toBeCloseTo(tiltLimit(600), 9);
    expect(topRight.rotateX).toBeCloseTo(tiltLimit(400), 9);
    const bottomLeft = tiltToward(0, 400, 600, 400);
    expect(bottomLeft.rotateY).toBeCloseTo(-tiltLimit(600), 9);
    expect(bottomLeft.rotateX).toBeCloseTo(-tiltLimit(400), 9);
  });

  it("a pointer outside the box is held at its edge", () => {
    expect(tiltToward(-50, 900, 600, 400)).toEqual(tiltToward(0, 400, 600, 400));
  });
});
