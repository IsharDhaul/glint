import { describe, expect, it } from "vitest";
import type { Box } from "@/lib/motion/boxes";
import { CONSTELLATION, constellationPoints, drawConstellation, drawProgress, insideBox, LAP_SECONDS, lapPoint, segmentCrossesBox } from "@/components/sky/draw/constellation";
import { buildDust, DUST, dustCount, drawDust, type DustEnv, edgePoint, placeDust, stepDust } from "@/components/sky/draw/dust";
import { buildCluster, buildField, CLUSTER, depthOf, DEPTHS, FIELD, type FieldPose, leanOffset, PHOTO_DEPTH, placeStar, scrollOffset, starAlpha, starCount, tileWidth } from "@/components/sky/draw/field";
import { drawRail, RAIL, railCurrent, railPosition, railShown } from "@/components/sky/draw/rail";
import { byTint, createShootingStars, drawCluster, drawStars, SHOOTING, stepShootingStars, type Palette } from "@/components/sky/draw/stars";
import { recordingCtx } from "@/components/sky/testing";

const PALETTE: Palette = { stars: ["ink", "ink2", "soft", "lit"], dust: ["d0", "d1", "d2", "d3"], line: "line", lit: "lit" };
const pose = (over: Partial<FieldPose> = {}): FieldPose => ({ viewW: 1440, viewH: 900, dpr: 2, scroll: 0, leanX: 0, leanY: 0, travel: 0, progress: 0, time: 0, twinkle: false, fade: 1, ...over });

describe("depth mapping (MOTION.md §4)", () => {
  it("has the three layers of the table: shares, scroll rates and leans", () => {
    expect(DEPTHS).toEqual([
      { share: 0.5, scroll: 0.72, lean: 70 },
      { share: 0.35, scroll: 0.86, lean: 40 },
      { share: 0.15, scroll: 0.98, lean: 14 },
    ]);
    expect(PHOTO_DEPTH).toEqual({ scrollMin: 0.55, scrollMax: 0.66, lean: 40 });
  });

  it("puts a uniform draw in far, mid or near by share", () => {
    expect([0, 0.49, 0.5, 0.84, 0.85, 0.999].map(depthOf)).toEqual([0, 0, 1, 1, 2, 2]);
  });

  it("leans far stars most and near stars least, toward the cursor, and never past the table's maximum", () => {
    // Pointer at the right edge of the window: +0.5.
    expect([0, 1, 2].map((d) => leanOffset(d as 0 | 1 | 2, 0.5))).toEqual([70, 40, 14]);
    expect([0, 1, 2].map((d) => leanOffset(d as 0 | 1 | 2, -0.25))).toEqual([-35, -20, -7]);
    expect(leanOffset(0, 3)).toBe(70); // a pointer outside the window does not lean it further
    expect(leanOffset(0, 0)).toBe(0); // no pointer, no lean
  });

  it("moves near stars most with scroll and far stars least; content moves 1", () => {
    const moved = [0, 1, 2].map((d) => scrollOffset(d as 0 | 1 | 2, 1000));
    expect(moved).toEqual([720, 860, 980]);
    expect(moved.every((m) => m < 1000)).toBe(true);
  });
});

describe("the star field", () => {
  const field = buildField();

  it("is the same on every load: the seed decides it", () => {
    const again = buildField();
    expect(Array.from(again.u.slice(0, 50))).toEqual(Array.from(field.u.slice(0, 50)));
    expect(Array.from(again.depth)).toEqual(Array.from(field.depth));
    expect(Array.from(buildField(7).u.slice(0, 50))).not.toEqual(Array.from(field.u.slice(0, 50)));
  });

  it("stays inside the budget: 5,200 stars at most, whatever the window", () => {
    expect(field.n).toBe(5200);
    expect(FIELD.maxStars).toBe(5200);
    expect(starCount(1440)).toBeLessThan(5200);
    // The widest window: the field and every photo's own stars together are the budget, not more.
    expect(starCount(5120) + CLUSTER.count * CLUSTER.photos).toBe(5200);
    expect(starCount(390)).toBeGreaterThan(300);
  });

  it("splits about 50 / 35 / 15 between far, mid and near", () => {
    const counts = [0, 0, 0];
    for (const d of field.depth) counts[d]!++;
    expect(counts[0]! / field.n).toBeCloseTo(0.5, 1);
    expect(counts[1]! / field.n).toBeCloseTo(0.35, 1);
    expect(counts[2]! / field.n).toBeCloseTo(0.15, 1);
  });

  it("spikes only the brightest near stars, about 2% of the field", () => {
    let spiked = 0;
    for (let i = 0; i < field.n; i++) {
      if (!field.spike[i]) continue;
      spiked++;
      expect(field.depth[i]).toBe(2);
    }
    expect(spiked / field.n).toBeGreaterThan(0.012);
    expect(spiked / field.n).toBeLessThan(0.03);
  });

  it("far stars are one device pixel; mid and near are one or two", () => {
    for (let i = 0; i < field.n; i++) {
      if (field.depth[i] === 0) expect(field.size[i]).toBe(1);
      else expect([1, 2]).toContain(field.size[i]);
    }
  });

  it("twinkles far stars by 18% either way over 6 to 18 s, and nothing else", () => {
    for (let i = 0; i < 400; i++) {
      expect(field.period[i]).toBeGreaterThanOrEqual(6);
      expect(field.period[i]).toBeLessThanOrEqual(18);
      const base = starAlpha(field, i, pose());
      let lo = 1;
      let hi = 0;
      for (let t = 0; t < 18; t += 0.25) {
        const a = starAlpha(field, i, pose({ twinkle: true, time: t }));
        lo = Math.min(lo, a);
        hi = Math.max(hi, a);
      }
      if (field.depth[i] === 0) {
        expect(hi).toBeLessThanOrEqual(Math.min(1, base * 1.18) + 1e-6);
        expect(lo).toBeGreaterThanOrEqual(base * 0.82 - 1e-6);
      } else {
        expect([lo, hi]).toEqual([base, base]);
      }
    }
  });
});

describe("placing a star", () => {
  const field = buildField();
  const at: [number, number] = [0, 0];
  const where = (i: number, p: FieldPose): [number, number] | null => (placeStar(field, i, p, at) ? [at[0], at[1]] : null);
  // The first on-screen star of each depth, well away from the window's edges.
  const pick = (depth: number) => {
    for (let i = 0; i < field.n; i++) {
      const p = where(i, pose());
      if (field.depth[i] === depth && p && p[0] > 200 && p[0] < 1200 && p[1] > 200 && p[1] < 700) return i;
    }
    throw new Error("no star");
  };

  it("moving the cursor moves near, mid and far stars by different amounts", () => {
    const shift = [0, 1, 2].map((d) => {
      const i = pick(d);
      return where(i, pose({ leanX: 0.5 }))![0] - where(i, pose())![0];
    });
    expect(shift).toEqual([70, 40, 14]);
  });

  it("scrolling moves each depth by its own rate, and scrolling back puts every star where it was", () => {
    for (const d of [0, 1, 2]) {
      const i = pick(d);
      const before = where(i, pose())!;
      const after = where(i, pose({ scroll: 100 }))!;
      expect(before[1] - after[1]).toBeCloseTo(100 * DEPTHS[d]!.scroll, 3);
      expect(where(i, pose({ scroll: 0 }))).toEqual(before);
    }
  });

  it("wraps round its tile, so the field never runs out", () => {
    const i = pick(0);
    const lap = FIELD.tile / DEPTHS[0].scroll; // one whole tile of far-layer travel
    const here = where(i, pose())!;
    const there = where(i, pose({ scroll: lap }))!;
    expect(there[0]).toBeCloseTo(here[0], 3);
    expect(there[1]).toBeCloseTo(here[1], 2);
    expect(tileWidth(1440)).toBe(1440 + 2 * FIELD.margin);
    expect(FIELD.margin).toBeGreaterThan(70 + 24); // the far layer's lean plus a route change
  });

  it("a route change shifts the whole field by its travel", () => {
    const i = pick(1);
    expect(where(i, pose({ travel: 24 }))![0] - where(i, pose())![0]).toBeCloseTo(24, 3);
  });

  it("dollies by up to 6% across the page, about the centre of the window", () => {
    const i = pick(2);
    const start = where(i, pose())!;
    const end = where(i, pose({ progress: 1 }))!;
    expect((end[0] - 720) / (start[0] - 720)).toBeCloseTo(1.06, 5);
    expect((end[1] - 450) / (start[1] - 450)).toBeCloseTo(1.06, 5);
  });
});

describe("drawing the stars", () => {
  const field = buildField();
  const tints = byTint(field.tint);

  it("snaps every star to device pixels: whole coordinates, whole sizes", () => {
    const ctx = recordingCtx();
    const drawn = drawStars(ctx, field, starCount(1440), pose({ leanX: 0.137, leanY: -0.211, scroll: 333.3, dpr: 1.884 }), PALETTE, tints);
    expect(drawn).toBeGreaterThan(300);
    for (const r of ctx.rects) {
      expect(Number.isInteger(r.x) && Number.isInteger(r.y) && Number.isInteger(r.w) && Number.isInteger(r.h)).toBe(true);
    }
  });

  it("draws the first `count` stars only, and sets a colour once per tint", () => {
    const ctx = recordingCtx();
    const few = drawStars(ctx, field, 200, pose(), PALETTE, tints);
    expect(few).toBeLessThanOrEqual(200);
    expect(new Set(ctx.rects.map((r) => r.fill)).size).toBeLessThanOrEqual(4);
  });

  it("fades in with the sky: nothing at 0, everything at 1", () => {
    const ctx = recordingCtx();
    expect(drawStars(ctx, field, 2000, pose({ fade: 0 }), PALETTE, tints)).toBe(0);
    expect(drawStars(ctx, field, 2000, pose({ fade: 1 }), PALETTE, tints)).toBeGreaterThan(0);
    expect(Math.max(...ctx.rects.map((r) => r.alpha))).toBeLessThanOrEqual(1);
  });
});

describe("a little more density inside each photo (MOTION.md §4)", () => {
  const cluster = buildCluster();
  // A photo layer 900 px square with its top-left corner at (200, 100).
  const draw = (strength: number, left = 200, top = 100, layer = 0) => {
    const ctx = recordingCtx();
    const n = drawCluster(ctx, cluster, layer, left, top, 900, 900, 0.5, strength, 1440, 1100, 1, PALETTE);
    return { n, rects: ctx.rects };
  };

  it("adds 70 stars to a photo, gathered round its centre, the same ones on every load", () => {
    const { n, rects } = draw(1);
    expect(n).toBe(CLUSTER.count);
    expect(CLUSTER.count).toBe(70);
    const near = rects.filter((r) => Math.hypot(r.x - 650, r.y - 550) < 900 * 0.45).length;
    expect(near / n).toBeGreaterThan(0.9);
    expect(draw(1).rects).toEqual(rects);
    expect(Array.from(buildCluster().gx)).toEqual(Array.from(cluster.gx));
  });

  it("rides with the photo: moving the layer moves every one of them by the same amount", () => {
    const here = draw(1).rects;
    const there = draw(1, 240, 70).rects;
    expect(there.map((r) => [r.x - 40, r.y + 30])).toEqual(here.map((r) => [r.x, r.y]));
  });

  it("comes and goes with the photo: nothing when it is not showing, fainter when it is faint", () => {
    expect(draw(0).n).toBe(0);
    const faint = draw(0.25).rects;
    const full = draw(1).rects;
    for (let i = 0; i < full.length; i++) expect(faint[i]!.alpha).toBeLessThan(full[i]!.alpha);
  });

  it("each photo has its own stars, and they are snapped to device pixels", () => {
    const a = draw(1, 200, 100, 0).rects.map((r) => [r.x, r.y]);
    const b = draw(1, 200, 100, 1).rects.map((r) => [r.x, r.y]);
    expect(b).not.toEqual(a);
    for (const r of draw(1, 200.3, 100.7).rects) expect(Number.isInteger(r.x) && Number.isInteger(r.y)).toBe(true);
  });
});

describe("shooting stars", () => {
  it("one every 15 to 25 s, in the same order on every load", () => {
    const s = createShootingStars(1);
    const starts: number[] = [];
    for (let t = 0; t < 200; t += 0.1) {
      const was = s.live;
      stepShootingStars(s, t, 1440, 900);
      if (s.live && s.live !== was) starts.push(s.live.born);
    }
    expect(starts.length).toBeGreaterThanOrEqual(7);
    for (let i = 1; i < starts.length; i++) {
      const gap = starts[i]! - starts[i - 1]!;
      expect(gap).toBeGreaterThanOrEqual(SHOOTING.minGap - 0.2);
      expect(gap).toBeLessThanOrEqual(SHOOTING.maxGap + 2.3); // the gap is measured from the start; one may still be alive
    }
    const again = createShootingStars(1);
    stepShootingStars(again, 30, 1440, 900);
    expect(again.live).not.toBeNull();
  });
});

describe("dust", () => {
  const env = (over: Partial<DustEnv> = {}): DustEnv => ({ viewW: 1440, viewH: 900, dt: 1 / 60, time: 0, scrolled: 0, pointerX: 0, pointerY: 0, pointerOn: false, target: null, tight: 0, orbit: 0, ...over });

  it("stays inside the budget: 1,100 points at most; half on a slow device", () => {
    expect(DUST.max).toBe(1100);
    expect(dustCount(1440, 900)).toBe(864);
    expect(dustCount(3840, 2160)).toBe(1100);
    expect(dustCount(1440, 900, 0.5)).toBe(432);
  });

  it("near the cursor it drifts after it; further than 320 px it does not notice", () => {
    const dust = buildDust();
    placeDust(dust, 1440, 900);
    dust.x[0] = 800;
    dust.y[0] = 450;
    dust.x[1] = 100;
    dust.y[1] = 100;
    const still = buildDust();
    placeDust(still, 1440, 900);
    still.x[0] = 800;
    still.y[0] = 450;
    still.x[1] = 100;
    still.y[1] = 100;
    for (let i = 0; i < 120; i++) {
      stepDust(dust, 2, env({ pointerOn: true, pointerX: 700, pointerY: 450, time: i / 60 }));
      stepDust(still, 2, env({ time: i / 60 }));
    }
    expect(dust.x[0]!).toBeLessThan(still.x[0]! - 5); // drawn toward the cursor at x 700
    expect(dust.x[1]).toBeCloseTo(still.x[1]!, 5); // 700 px away: untouched
  });

  it("never moves faster than 6 px a frame, however hard it is pulled", () => {
    const dust = buildDust();
    placeDust(dust, 1440, 900);
    const target: Box = { x: 600, y: 300, w: 300, h: 200 };
    let fastest = 0;
    for (let i = 0; i < 240; i++) {
      stepDust(dust, 600, env({ target, tight: 1, pointerOn: true, pointerX: 720, pointerY: 450, time: i / 60, orbit: i * 0.001 }));
      for (let j = 0; j < 600; j++) fastest = Math.max(fastest, Math.hypot(dust.vx[j]!, dust.vy[j]!));
    }
    expect(fastest).toBeLessThanOrEqual(DUST.maxSpeed + 1e-4);
  });

  it("a third gathers on the active box's edge, outside the box; the rest stays free", () => {
    const dust = buildDust();
    placeDust(dust, 1440, 900);
    const target: Box = { x: 500, y: 300, w: 400, h: 240 };
    const n = dustCount(1440, 900);
    for (let i = 0; i < 900; i++) stepDust(dust, n, env({ target, time: i / 60, orbit: i * DUST.orbit / 60 }));
    let gathering = 0;
    let onEdge = 0;
    for (let i = 0; i < n; i++) {
      if (dust.rank[i]! >= DUST.gather) continue;
      gathering++;
      // Within its margin (at most 43 px) and wobble of the box's edge, and not deep inside it.
      const dx = Math.max(target.x - dust.x[i]!, 0, dust.x[i]! - (target.x + target.w));
      const dy = Math.max(target.y - dust.y[i]!, 0, dust.y[i]! - (target.y + target.h));
      const deepInside = dust.x[i]! > target.x + 12 && dust.x[i]! < target.x + target.w - 12 && dust.y[i]! > target.y + 12 && dust.y[i]! < target.y + target.h - 12;
      if (Math.hypot(dx, dy) < 60 && !deepInside) onEdge++;
    }
    expect(gathering / n).toBeGreaterThan(0.28);
    expect(gathering / n).toBeLessThan(0.39);
    expect(onEdge / gathering).toBeGreaterThan(0.95);
  });

  it("tightening pulls the gathered dust closer to the edge", () => {
    const loose = buildDust();
    const tight = buildDust();
    placeDust(loose, 1440, 900);
    placeDust(tight, 1440, 900);
    const target: Box = { x: 500, y: 300, w: 400, h: 240 };
    for (let i = 0; i < 900; i++) {
      stepDust(loose, 600, env({ target, time: i / 60 }));
      stepDust(tight, 600, env({ target, time: i / 60, tight: 1 }));
    }
    const spread = (d: typeof loose) => {
      let sum = 0;
      let k = 0;
      for (let i = 0; i < 600; i++) {
        if (d.rank[i]! >= DUST.gather) continue;
        const dx = Math.max(target.x - d.x[i]!, 0, d.x[i]! - (target.x + target.w));
        const dy = Math.max(target.y - d.y[i]!, 0, d.y[i]! - (target.y + target.h));
        sum += Math.hypot(dx, dy);
        k++;
      }
      return sum / k;
    };
    expect(spread(tight)).toBeLessThan(spread(loose) * 0.6);
  });

  it("stretches with scroll velocity by 14 px at most, and not at all at rest", () => {
    const dust = buildDust();
    placeDust(dust, 1440, 900);
    const tints = byTint(dust.tint);
    const ctx = recordingCtx();
    drawDust(ctx, dust, 800, 1, 99999, 1, PALETTE, tints);
    expect(Math.max(...ctx.rects.map((r) => r.h))).toBeLessThanOrEqual(DUST.stretch);
    expect(Math.max(...ctx.rects.map((r) => r.h))).toBeGreaterThan(8);
    ctx.reset();
    drawDust(ctx, dust, 800, 1, 0, 1, PALETTE, tints);
    expect(Math.max(...ctx.rects.map((r) => r.h))).toBeLessThanOrEqual(2);
  });

  it("is the same dust on every load, and stands where the seed put it until it is stepped", () => {
    const a = buildDust();
    const b = buildDust();
    placeDust(a, 1440, 900);
    placeDust(b, 1440, 900);
    expect(Array.from(a.x.slice(0, 40))).toEqual(Array.from(b.x.slice(0, 40)));
    stepDust(a, 100, env({ dt: 0 }));
    expect(Array.from(a.x.slice(0, 40))).toEqual(Array.from(b.x.slice(0, 40)));
  });

  it("edgePoint walks the box's border, `margin` px outside it", () => {
    const box: Box = { x: 100, y: 100, w: 200, h: 100 };
    const p: [number, number] = [0, 0];
    edgePoint(box, 0, 0, p);
    expect(p).toEqual([100, 100]);
    edgePoint(box, 0.5, 0, p);
    expect(p).toEqual([300, 200]);
    for (let u = 0; u < 1; u += 0.013) {
      edgePoint(box, u, 10, p);
      expect(insideBox(p[0], p[1], box)).toBe(false);
    }
  });
});

describe("the constellation", () => {
  const boxes: Box[] = [
    { x: 300, y: 200, w: 600, h: 400 },
    { x: 0, y: 0, w: 1440, h: 900 },
    { x: 700, y: -300, w: 40, h: 2000 },
    { x: 20, y: 500, w: 1, h: 1 },
  ];

  it("has eight points and none of them falls inside the box", () => {
    for (const box of boxes) {
      for (let id = 0; id < 200; id++) {
        const p = constellationPoints(box, id);
        expect(p).toHaveLength(CONSTELLATION.points * 2);
        for (let j = 0; j < 8; j++) expect(insideBox(p[j * 2]!, p[j * 2 + 1]!, box)).toBe(false);
      }
    }
  });

  it("no line between neighbours crosses the box, the closing line included", () => {
    for (const box of boxes) {
      for (let id = 0; id < 200; id++) {
        const p = constellationPoints(box, id);
        for (let j = 0; j < 8; j++) {
          const k = (j + 1) % 8;
          expect(segmentCrossesBox(p[j * 2]!, p[j * 2 + 1]!, p[k * 2]!, p[k * 2 + 1]!, box)).toBe(false);
        }
      }
    }
    // The check itself: a line through the middle does cross.
    expect(segmentCrossesBox(0, 400, 1440, 400, boxes[0]!)).toBe(true);
  });

  it("is the same shape for the same box and id, and a different one for another id", () => {
    expect(constellationPoints(boxes[0]!, 3)).toEqual(constellationPoints(boxes[0]!, 3));
    expect(constellationPoints(boxes[0]!, 3)).not.toEqual(constellationPoints(boxes[0]!, 4));
  });

  it("draws over 3.2 s after a short delay", () => {
    expect(drawProgress(0)).toBe(0);
    expect(drawProgress(CONSTELLATION.delay)).toBe(0);
    expect(drawProgress(CONSTELLATION.delay + 1.6)).toBeGreaterThan(0.5);
    expect(drawProgress(CONSTELLATION.delay + 3.2)).toBe(1);
    expect(CONSTELLATION.draw).toBe(3.2);
  });

  it("is drawn at 30% opacity, lines in order", () => {
    const ctx = recordingCtx();
    const p = constellationPoints(boxes[0]!, 1);
    drawConstellation(ctx, p, 0.5, 1, 1, PALETTE);
    expect(ctx.lines).toHaveLength(4); // half of eight
    expect(ctx.lines.every((l) => l.alpha === 0.3 && l.stroke === "line")).toBe(true);
    ctx.reset();
    drawConstellation(ctx, p, 1, 1, 1, PALETTE);
    expect(ctx.lines).toHaveLength(8);
    ctx.reset();
    drawConstellation(ctx, p, 1, 0, 1, PALETTE);
    expect(ctx.lines).toHaveLength(0);
  });

  it("the streaming point laps the border in 12 s", () => {
    const box = boxes[0]!;
    const a: [number, number] = [0, 0];
    const b: [number, number] = [0, 0];
    lapPoint(box, 0, a);
    lapPoint(box, LAP_SECONDS, b);
    expect(b[0]).toBeCloseTo(a[0], 6);
    expect(b[1]).toBeCloseTo(a[1], 6);
    lapPoint(box, LAP_SECONDS / 2, b);
    expect(b).toEqual([box.x + box.w, box.y + box.h]);
    expect(LAP_SECONDS).toBe(12);
  });
});

describe("the rail", () => {
  const centres = [1000, 2000, 3500, 4000];

  it("lights the stop the reader is on", () => {
    expect(railCurrent(railPosition(centres, 0), 4)).toBe(0);
    expect(railCurrent(railPosition(centres, 1400), 4)).toBe(0);
    expect(railCurrent(railPosition(centres, 1600), 4)).toBe(1);
    expect(railCurrent(railPosition(centres, 3400), 4)).toBe(2);
    expect(railCurrent(railPosition(centres, 9999), 4)).toBe(3);
    expect(railPosition(centres, 2750)).toBe(1.5);
  });

  it("needs two exhibits and a window wide enough for a margin", () => {
    expect(railShown(1, 1440)).toBe(false);
    expect(railShown(2, 1440)).toBe(true);
    expect(railShown(4, 390)).toBe(false);
    const ctx = recordingCtx();
    drawRail(ctx, 4, 1.2, 390, 800, 2, 1, PALETTE);
    expect(ctx.rects).toHaveLength(0);
  });

  it("draws one star per stop at the right edge, the current one in the highlight", () => {
    const ctx = recordingCtx();
    drawRail(ctx, 4, 1.2, 1440, 900, 1, 1, PALETTE);
    const stars = ctx.rects.filter((r) => r.w === r.h);
    expect(stars.filter((r) => r.fill === "lit")).toHaveLength(1);
    expect(stars.filter((r) => r.fill === "line")).toHaveLength(3);
    for (const r of stars) expect(Math.abs(r.x + r.w / 2 - (1440 - RAIL.inset))).toBeLessThanOrEqual(1);
  });
});
