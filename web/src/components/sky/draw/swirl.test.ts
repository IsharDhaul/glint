import { describe, expect, it } from "vitest";
import type { Box } from "@/lib/motion/boxes";
import { buildDust } from "@/components/sky/draw/dust";
import { edgeDistance, fieldSwirl, ringMargin, ringPoint, SWIRL, swirlDust, swirlPoint, swirlProgress } from "@/components/sky/draw/swirl";

// The composer at 1440 × 900 on /nebula: 712 × 138, its centre right of the window's (the chat list).
const BAR: Box = { x: 506, y: 375, w: 712, h: 138 };
const CX = BAR.x + BAR.w / 2;
const CY = BAR.y + BAR.h / 2;

/** Points scattered over a 1440 × 900 window, seeded: where the dust might be when the galaxy starts. */
function scatter(n = 600): [number, number][] {
  let a = 7;
  const rnd = () => ((a = (a * 16807) % 2147483647) - 1) / 2147483646;
  return Array.from({ length: n }, () => [rnd() * 1440, rnd() * 900]);
}

const out: [number, number] = [0, 0];
const radius = (x: number, y: number) => Math.hypot(x - CX, y - CY);
/** How far out a point is in the bar's own measure: 1 on the edge pushed out by `m`. */
const boxNorm = (x: number, y: number, m: number) => Math.max(Math.abs(x - CX) / (BAR.w / 2 + m), Math.abs(y - CY) / (BAR.h / 2 + m));
const outside = (x: number, y: number, m: number) => boxNorm(x, y, m) > 1 + 1e-9;

describe("the galaxy (MOTION.md §9a)", () => {
  it("progress 0 is where the dust was", () => {
    for (const [x, y] of scatter()) {
      swirlPoint(x, y, BAR, 0, 4, out);
      expect(out[0]).toBeCloseTo(x, 9);
      expect(out[1]).toBeCloseTo(y, 9);
    }
  });

  it("progress 1 is on the ring: the bar's edge pushed out by the point's margin", () => {
    for (const [x, y] of scatter()) {
      if (!outside(x, y, 4)) continue;
      swirlPoint(x, y, BAR, 1, 4, out);
      expect(boxNorm(out[0], out[1], 4)).toBeCloseTo(1, 6);
    }
  });

  it("the radius never grows, frame by frame", () => {
    for (const [x, y] of scatter(300)) {
      let last = radius(x, y);
      for (let k = 1; k <= 120; k++) {
        swirlPoint(x, y, BAR, k / 120, 4, out);
        const r = radius(out[0], out[1]);
        expect(r).toBeLessThanOrEqual(last + 1e-6);
        last = r;
      }
    }
  });

  it("a point that starts inside the ring stays where it is", () => {
    for (const [x, y] of [
      [CX, CY + 10],
      [BAR.x + 20, CY],
      [CX + 300, BAR.y - 2],
    ] as const) {
      for (const p of [0.3, 0.7, 1]) {
        swirlPoint(x, y, BAR, p, 4, out);
        expect(out).toEqual([x, y]);
      }
    }
  });

  it("no point turns more than three quarters of a turn", () => {
    for (const [x, y] of scatter(300)) {
      if (!outside(x, y, 4)) continue;
      let prev = Math.atan2(y - CY, x - CX);
      let turned = 0;
      for (let k = 1; k <= 240; k++) {
        swirlPoint(x, y, BAR, k / 240, 4, out);
        const a = Math.atan2(out[1] - CY, out[0] - CX);
        let d = a - prev;
        while (d > Math.PI) d -= 2 * Math.PI;
        while (d < -Math.PI) d += 2 * Math.PI;
        turned += d;
        expect(Math.abs(turned)).toBeLessThanOrEqual(0.75 * 2 * Math.PI + 1e-6);
        prev = a;
      }
      // And the whole of it turns the way the galaxy spins: half a turn, end to end.
      expect(turned * SWIRL.spin).toBeCloseTo(Math.PI, 5);
    }
  });

  it("the ring closes as the bar lands, at `slow`, and holds until `scene`", () => {
    // The feel check steps through 300 to 500 ms: by 300 ms every point has come nine tenths of the
    // way in; from 400 ms (`slow`, the bar's glide) to 700 ms (`scene`) every point is on the ring.
    expect(SWIRL.close * SWIRL.seconds).toBeCloseTo(0.4, 9);
    for (const [x, y] of scatter(300)) {
      if (!outside(x, y, 4)) continue;
      const r0 = radius(x, y);
      swirlPoint(x, y, BAR, 0.3 / SWIRL.seconds, 4, out);
      const ring0 = edgeDistance((x - CX) / r0, (y - CY) / r0, BAR.w / 2 + 4, BAR.h / 2 + 4);
      expect((r0 - radius(out[0], out[1])) / (r0 - ring0)).toBeGreaterThan(0.9);
      const landed: [number, number] = [0, 0];
      ringPoint(x, y, BAR, 4, landed);
      for (const ms of [400, 500, 600, 700]) {
        swirlPoint(x, y, BAR, ms / 1000 / SWIRL.seconds, 4, out);
        expect(Math.hypot(out[0] - landed[0], out[1] - landed[1])).toBeLessThan(1e-6);
      }
    }
  });

  it("a still sky is already at the end; otherwise it runs for `scene`", () => {
    expect(swirlProgress(0, true)).toBe(1);
    expect(swirlProgress(0, false)).toBe(0);
    expect(swirlProgress(SWIRL.seconds / 2, false)).toBeCloseTo(0.5, 9);
    expect(swirlProgress(10, false)).toBe(1);
    expect(SWIRL.seconds).toBe(0.7);
  });

  it("the star field turns at most 3° and dollies 1 to 1.03", () => {
    let most = 0;
    for (let k = 0; k <= 100; k++) {
      const f = fieldSwirl(k / 100);
      most = Math.max(most, Math.abs(f.turn));
      expect(Math.abs(f.turn)).toBeLessThanOrEqual((3 * Math.PI) / 180 + 1e-12);
      expect(f.zoom).toBeGreaterThanOrEqual(1);
      expect(f.zoom).toBeLessThanOrEqual(1.03 + 1e-12);
    }
    expect(most).toBeCloseTo((3 * Math.PI) / 180, 9);
    expect(fieldSwirl(0)).toEqual({ turn: 0, zoom: 1 });
    // MOTION.md §9a: "at 3° no star moves more than about 40 px on a 1440 px window". That holds
    // for a turn about the window's centre (the corners move 44 px). About the bar's centre on
    // /nebula, right of the window's, the farthest corner is 975 px away: the turn alone moves it
    // 51 px and the turn with the dolly 59.5 px (recorded in docs/decisions/WT-73.md).
    const chord = (d: number, turn: number, zoom: number) => d * Math.hypot(zoom * Math.cos(turn) - 1, zoom * Math.sin(turn));
    const t3 = (3 * Math.PI) / 180;
    expect(chord(Math.hypot(720, 450), t3, 1)).toBeCloseTo(44.45, 1);
    const far = Math.max(Math.hypot(CX, CY), Math.hypot(CX, 900 - CY), Math.hypot(1440 - CX, CY), Math.hypot(1440 - CX, 900 - CY));
    expect(far).toBeCloseTo(975.2, 0);
    expect(chord(far, t3, 1)).toBeCloseTo(51.05, 1);
    expect(chord(far, t3, 1.03)).toBeCloseTo(59.5, 1);
  });

  it("moves the dust in place and leaves it at rest", () => {
    const dust = buildDust(11, 200);
    for (let i = 0; i < dust.n; i++) {
      dust.x[i] = dust.fx[i]! * 1440;
      dust.y[i] = dust.fy[i]! * 900;
      dust.vx[i] = 1;
      dust.vy[i] = -1;
    }
    const fromX = Float32Array.from(dust.x);
    const fromY = Float32Array.from(dust.y);
    swirlDust(dust, 150, fromX, fromY, BAR, 1);
    for (let i = 0; i < 150; i++) {
      expect(dust.vx[i]).toBe(0);
      expect(dust.vy[i]).toBe(0);
      const m = ringMargin(dust.margin[i]!);
      if (outside(fromX[i]!, fromY[i]!, m)) expect(boxNorm(dust.x[i]!, dust.y[i]!, m)).toBeCloseTo(1, 3);
    }
    // Points past `count` are not touched.
    expect(dust.x[150]).toBe(fromX[150]);
    expect(dust.vx[150]).toBe(1);
  });
});
