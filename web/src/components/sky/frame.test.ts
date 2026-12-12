import { describe, expect, it } from "vitest";
import type { Watched } from "@/lib/motion/boxes";
import { createSignalStore } from "@/lib/motion/signals";
import { DURATION } from "@/lib/motion/tokens";
import type { Act } from "@/components/sky/acts";
import { photoFrame, type PhotoPose } from "@/components/sky/acts";
import { DUST } from "@/components/sky/draw/dust";
import { buildField, type FieldPose, placeStar } from "@/components/sky/draw/field";
import { ringMargin, SWIRL } from "@/components/sky/draw/swirl";
import type { Palette } from "@/components/sky/draw/stars";
import { createArrival, createScene, dollyProgress, type FocusEntry, type RevealEntry, runFrame, type Scene, type Sinks, sizeScene, skyFade } from "@/components/sky/frame";
import { GuardedElement, LAYOUT_READS, recordingCtx } from "@/components/sky/testing";
import { nextWork } from "@/components/sky/work";

const PALETTE: Palette = { stars: ["ink", "ink", "soft", "lit"], dust: ["d0", "d1", "d2", "d3"], line: "line", lit: "lit" };

/** A cached record for a guarded element: what an observer would have measured, in page coordinates. */
function record(x: number, y: number, w: number, h: number): Watched {
  return { el: new GuardedElement() as unknown as Element, box: { x, y, w, h }, has: true, seen: true };
}

function focusEntry(id: number, rec: Watched): FocusEntry {
  return { id, record: rec, box: rec.box, has: true, focused: false, rail: true };
}

interface Stage {
  scene: Scene;
  ctx: ReturnType<typeof recordingCtx>;
  sinks: Sinks;
  poses: PhotoPose[];
  reveals: Map<number, number>;
  actives: (number | null)[];
  /** What the last frame returned: true while something beyond the ambient drift is in motion. */
  busy: boolean;
  /** Run `n` frames at 60 Hz, as frames: a layout read inside any of them throws. */
  run(n: number): void;
}

/** A page like the dev page: a header act with the Cliffs, a section act, three exhibits, a reveal. */
function stage(still = false): Stage {
  const store = Object.assign(createSignalStore(), { viewW: 1440, viewH: 900, pageH: 6000 });
  const scene = createScene(store);
  scene.palette = PALETTE;
  scene.still = still;
  sizeScene(scene, 1440, 900, 2);
  const acts: Act[] = [
    { id: "hero", kind: "header", photo: "cliffs", side: "top", strength: 0.16, mirror: false, turn: 1, rate: 0.55, box: record(0, 0, 1440, 700).box, has: true },
    { id: "one", kind: "section", photo: "orion", side: "left", strength: 0.16, mirror: false, turn: 1, rate: 0.6, box: record(0, 1400, 1440, 800).box, has: true },
  ];
  scene.photos = acts.map((act) => ({ act, frame: photoFrame(act, 1440, 900), pose: { x: 0, y: 0, scale: 1, rotate: 0, opacity: 0 } }));
  const exhibits = [record(200, 1500, 500, 300), record(700, 2600, 500, 300), record(200, 3700, 500, 300)];
  scene.focus = exhibits.map((rec, i) => focusEntry(i + 1, rec));
  scene.railCentres = exhibits.map((rec) => rec.box.y + rec.box.h / 2);
  const reveal: RevealEntry = { record: record(200, 1500, 500, 300), reach: 270, last: -1, id: 9 };
  scene.reveals = [reveal];
  const ctx = recordingCtx();
  const poses: PhotoPose[] = [];
  const reveals = new Map<number, number>();
  const actives: (number | null)[] = [];
  const sinks: Sinks = {
    photo: (i, pose) => {
      poses[i] = { ...pose };
    },
    reveal: (id, p) => reveals.set(id, p),
    active: (id) => actives.push(id),
  };
  let now = 1000;
  const made: Stage = {
    scene,
    ctx,
    sinks,
    poses,
    reveals,
    actives,
    busy: true,
    run(n) {
      for (let i = 0; i < n; i++) {
        now += 1000 / 60;
        ctx.reset();
        made.busy = GuardedElement.frame(() => runFrame(scene, ctx, now, sinks));
      }
    },
  };
  return made;
}

describe("the frame reads no layout", () => {
  it("runs a full page for ten seconds (scroll, pointer, hover, work states) without one layout read", () => {
    GuardedElement.reads = [];
    const s = stage();
    const { store } = { store: s.scene.signals };
    s.run(30);
    // Scroll down through the exhibits and back, moving the pointer across them.
    for (let i = 0; i < 240; i++) {
      store.scrollY = i < 120 ? i * 30 : (240 - i) * 30;
      store.pointerOn = true;
      store.pointerX = 200 + ((i * 7) % 1000);
      store.pointerY = 100 + ((i * 5) % 700);
      s.run(1);
    }
    // Nebula at work on a box, through every state.
    const prompt = record(300, 200, 600, 60);
    const result = record(300, 400, 600, 200);
    for (const state of ["sent", "streaming", "done", "failed", "idle"] as const) {
      s.scene.work = nextWork(s.scene.work, state, state === "done" ? result : state === "idle" || state === "failed" ? undefined : prompt, s.scene.time);
      s.run(60);
    }
    expect(GuardedElement.reads).toEqual([]);
    expect(s.ctx.rects.length).toBeGreaterThan(500);
  });

  it("the guard works: a frame that reads layout fails", () => {
    const s = stage();
    const reader: Sinks = { ...s.sinks, photo: () => void s.scene.focus[0]!.record.el.getBoundingClientRect() };
    expect(() => GuardedElement.frame(() => runFrame(s.scene, s.ctx, 2000, reader))).toThrow("layout read inside a frame: getBoundingClientRect");
    for (const name of LAYOUT_READS) {
      const el = new GuardedElement() as unknown as Record<string, unknown>;
      expect(() => GuardedElement.frame(() => (typeof el[name] === "function" ? (el[name] as () => unknown)() : el[name]))).toThrow(name);
    }
    // Outside a frame (an observer's callback) the same read is allowed.
    expect(() => new GuardedElement().getBoundingClientRect()).not.toThrow();
  });
});

describe("one frame", () => {
  it("clears and redraws the canvas: stars, dust and the rail", () => {
    const s = stage();
    s.run(200); // past the fade-in
    expect(s.ctx.clears).toBe(1);
    expect(s.scene.drawn).toBeGreaterThan(400);
    expect(s.ctx.rects.filter((r) => r.fill.startsWith("d")).length).toBe(864); // every dust point at 1440 × 900
    expect(s.ctx.lines.filter((l) => l.stroke === "line").length).toBeGreaterThanOrEqual(2); // the rail's two lines
  });

  it("the sky fades in over `ambient`, behind content that is already there", () => {
    expect(skyFade(0, false)).toBe(0);
    expect(skyFade(DURATION.ambient / 1000, false)).toBe(1);
    expect(skyFade(1.2, false)).toBeGreaterThan(0.8);
    expect(skyFade(0, true)).toBe(1); // reduced motion: no fade
  });

  it("points at the exhibit nearest the centre, tells the sink once, and draws its constellation", () => {
    const s = stage();
    s.scene.signals.scrollY = 1300; // exhibit one is near the eye line
    s.run(400);
    expect(s.actives).toEqual([1]);
    const lines = s.ctx.lines.filter((l) => l.alpha === 0.3);
    expect(lines).toHaveLength(8); // fully drawn after 3.2 s
    s.scene.signals.scrollY = 2400; // exhibit two
    s.run(120);
    expect(s.actives).toEqual([1, 2]);
  });

  it("hover beats the centre", () => {
    const s = stage();
    Object.assign(s.scene.signals, { scrollY: 1300, pointerOn: true, pointerX: 900, pointerY: 2700 - 1300 + 20 });
    s.scene.signals.viewH = 2000; // a tall window showing both
    s.run(5);
    expect(s.actives.at(-1)).toBe(2);
  });

  it("Nebula at work outranks the registry, and done hands back", () => {
    const s = stage();
    s.scene.signals.scrollY = 1300;
    s.run(30);
    expect(s.scene.active?.id).toBe(1);
    const prompt = record(300, 1400, 600, 60);
    s.scene.work = nextWork(s.scene.work, "sent", prompt, s.scene.time);
    s.run(30);
    expect(s.scene.active).toBeNull();
    expect(s.actives.at(-1)).toBeNull();
    s.scene.work = nextWork(s.scene.work, "idle", undefined, s.scene.time);
    s.run(2);
    expect(s.scene.active?.id).toBe(1);
  });

  it("streaming draws the travelling point; no other state does", () => {
    const s = stage();
    s.scene.signals.scrollY = 1300;
    const prompt = record(300, 1400, 600, 60);
    s.scene.work = nextWork(s.scene.work, "sent", prompt, s.scene.time);
    s.run(200);
    const litSent = s.ctx.rects.filter((r) => r.fill === "lit" && r.x < 2600).length;
    s.scene.work = nextWork(s.scene.work, "streaming", undefined, s.scene.time);
    s.run(10);
    const litStreaming = s.ctx.rects.filter((r) => r.fill === "lit" && r.x < 2600).length;
    expect(litStreaming - litSent).toBe(6); // the point and its tail
  });

  it("a working target that goes away is no target: the sky returns to idle and decorates no other box", () => {
    const s = stage();
    s.scene.signals.scrollY = 1300; // exhibit one is in the middle of the window
    const prompt = record(300, 1400, 600, 60);
    s.scene.work = nextWork(nextWork(s.scene.work, "sent", prompt, s.scene.time), "streaming", undefined, s.scene.time);
    s.run(60);
    const withPoint = s.ctx.rects.filter((r) => r.fill === "lit" && r.x < 2600).length;
    expect(s.scene.active).toBeNull(); // the work leads
    // The prompt bar unmounts (or is hidden) while streaming; nobody calls setWork("idle").
    prompt.has = false;
    s.run(1);
    expect(s.scene.work).toMatchObject({ state: "idle", target: null });
    // The travelling point (itself and its tail: six squares) went with it.
    const justAfter = s.ctx.rects.filter((r) => r.fill === "lit" && r.x < 2600).length;
    expect(withPoint - justAfter).toBe(6);
    s.run(400);
    expect(s.scene.active?.id).toBe(1); // the registry is back
    // On the exhibit now: its constellation's eight points and nothing else. No point laps it.
    const settled = s.ctx.rects.filter((r) => r.fill === "lit" && r.x < 2600).length;
    expect(settled - justAfter).toBe(8);
  });

  it("tightening and the travelling point never land on another box while the target is out of sight", () => {
    const s = stage();
    s.scene.signals.scrollY = 1300;
    const result = record(300, 9000, 600, 200); // far below the window
    result.seen = false;
    s.scene.work = nextWork(s.scene.work, "done", result, s.scene.time);
    s.run(80); // done has settled: the result is held, but it is not in the window
    expect(s.scene.work.state).toBe("idle");
    expect(s.scene.active?.id).toBe(1);
  });

  it("done returns to idle by itself after `scene`", () => {
    const s = stage();
    const result = record(300, 400, 600, 200);
    s.scene.work = nextWork(s.scene.work, "done", result, s.scene.time);
    s.run(30);
    expect(s.scene.work.state).toBe("done");
    s.run(20);
    expect(s.scene.work.state).toBe("idle");
  });

  it("a reveal on the motion-value path follows scroll and reverses with it", () => {
    const s = stage();
    s.run(5);
    expect(s.reveals.get(9)).toBe(0); // below the window
    s.scene.signals.scrollY = 735; // its top is 135 px into the window: half of its 270 px reach
    s.run(200);
    expect(s.reveals.get(9)).toBeCloseTo(0.5, 2);
    s.scene.signals.scrollY = 2000;
    s.run(200);
    expect(s.reveals.get(9)).toBe(1);
    s.scene.signals.scrollY = 735;
    s.run(200);
    expect(s.reveals.get(9)).toBeCloseTo(0.5, 2);
  });

  it("writes a photo pose every frame, and it stays inside the amplitude caps", () => {
    const s = stage();
    Object.assign(s.scene.signals, { pointerOn: true, pointerX: 1440, pointerY: 900 });
    let maxLean = 0;
    for (let i = 0; i < 300; i++) {
      s.scene.signals.scrollY = i * 12;
      s.run(1);
      maxLean = Math.max(maxLean, Math.abs(s.poses[0]!.x));
      for (const p of s.poses) {
        expect(p.opacity).toBeLessThanOrEqual(0.16);
        expect(p.scale).toBeLessThanOrEqual(1.08 * 1.012 + 1e-9);
        expect(Math.abs(p.rotate)).toBeLessThanOrEqual(1.5);
      }
    }
    expect(maxLean).toBeLessThanOrEqual(40);
    expect(maxLean).toBeGreaterThan(35);
  });

  it("a slow device steps down: half the dust, then no pointer follow, then a still sky", () => {
    const s = stage();
    let now = 5000;
    const slow = (n: number) => {
      for (let i = 0; i < n; i++) {
        now += 30;
        s.ctx.reset();
        runFrame(s.scene, s.ctx, now, s.sinks);
      }
    };
    slow(22);
    expect(s.scene.quality.level).toBe(1);
    expect(s.ctx.rects.filter((r) => r.fill.startsWith("d")).length).toBe(432);
    slow(20);
    expect(s.scene.quality.level).toBe(2);
    expect(s.scene.signals.follow).toBe(false);
    slow(20);
    expect(s.scene.quality.level).toBe(3);
    expect(s.ctx.lines).toHaveLength(0); // still: no rail, no constellation
  });

  it("says when only the ambient drift is left, so an idle sky can be drawn half as often", () => {
    const s = stage();
    s.run(30);
    expect(s.busy).toBe(false); // nothing driven: twinkle, drift and the slow fade-in only
    s.scene.signals.scrollY = 300;
    s.run(1);
    expect(s.busy).toBe(true); // a hand on the scroll
    s.run(240);
    expect(s.busy).toBe(false);
    Object.assign(s.scene.signals, { pointerOn: true, pointerX: 1200, pointerY: 200 });
    s.run(1);
    expect(s.busy).toBe(true); // the cursor moved: the lean is under way
    s.run(400);
    expect(s.busy).toBe(false);
    s.scene.work = nextWork(s.scene.work, "sent", record(300, 200, 600, 60), s.scene.time);
    s.run(120);
    expect(s.busy).toBe(true); // Nebula at work keeps the full rate
  });

  it("the step-down counts the display's frame gap when one is given, not the idle sky's doubled one", () => {
    const s = stage();
    let now = 0;
    // Drawn every other frame of a 60 Hz display: 33 ms between draws, 16.7 ms between frames.
    for (let i = 0; i < 100; i++) runFrame(s.scene, s.ctx, (now += 33.4), s.sinks, 16.7);
    expect(s.scene.quality.level).toBe(0);
    for (let i = 0; i < 25; i++) runFrame(s.scene, s.ctx, (now += 33.4), s.sinks);
    expect(s.scene.quality.level).toBe(1);
  });

  it("frames during the load grace do not count toward the step-down", () => {
    const s = stage();
    s.scene.qualityFrom = 4;
    let now = 0;
    for (let i = 0; i < 100; i++) runFrame(s.scene, s.ctx, (now += 30), s.sinks);
    expect(s.scene.quality.level).toBe(0);
  });
});

describe("a route change keeps the sky and swaps the page (MOTION.md §8)", () => {
  // What the engine does on a route change: the new page starts at its own scroll position, and the
  // field carries the difference.
  const leave = (s: ReturnType<typeof stage>, newScroll: number) => {
    const { scene } = s;
    const left = scene.signals.scroll.x;
    scene.dollyFrom = dollyProgress(scene, scene.time);
    scene.dollyAt = scene.time;
    scene.signals.scrollY = newScroll;
    scene.signals.scroll.x = newScroll;
    scene.signals.scroll.v = 0;
    scene.signals.prevScrollY = newScroll;
    scene.fieldScroll += left - newScroll;
    scene.dustScrollY = newScroll;
  };
  const stars = (s: ReturnType<typeof stage>) => s.ctx.rects.filter((r) => r.fill === "ink" || r.fill === "soft" || r.fill === "lit").map((r) => [r.x, r.y]);

  it("no star jumps: one frame after leaving a scrolled page, every star is within a pixel of where it was", () => {
    const s = stage();
    s.scene.photos = [];
    s.scene.focus = [];
    s.scene.railCentres = [];
    s.scene.signals.scrollY = 2400;
    s.run(300);
    const before = stars(s);
    const dust = Array.from(s.scene.dust.y.slice(0, 200));
    leave(s, 0); // the new page opens at its top
    s.run(1);
    const after = stars(s);
    expect(after.length).toBe(before.length);
    let moved = 0;
    for (let i = 0; i < before.length; i++) moved = Math.max(moved, Math.abs(after[i]![0]! - before[i]![0]!), Math.abs(after[i]![1]! - before[i]![1]!));
    expect(moved).toBeLessThanOrEqual(2); // device pixels at 2×: the dolly has only just begun to ease
    // The dust did not take the change of scroll for a drag.
    for (let i = 0; i < 200; i++) expect(Math.abs(s.scene.dust.y[i]! - dust[i]!)).toBeLessThan(8);
  });

  it("the dolly eases to the new page's over `slow` instead of jumping", () => {
    const s = stage();
    s.scene.signals.scrollY = 5100; // the bottom of a 6,000 px page: dolly 1
    s.run(300);
    expect(dollyProgress(s.scene, s.scene.time)).toBe(1);
    leave(s, 0);
    expect(dollyProgress(s.scene, s.scene.time)).toBe(1); // still where it was
    s.run(12); // 200 ms
    const mid = dollyProgress(s.scene, s.scene.time);
    expect(mid).toBeGreaterThan(0);
    expect(mid).toBeLessThan(1);
    expect(s.busy).toBe(true); // drawn on every frame while it eases
    s.run(18); // past 400 ms
    expect(dollyProgress(s.scene, s.scene.time)).toBe(0);
  });

  it("leaving a still sky does not fade the stars in again from nothing", () => {
    const s = stage(true);
    s.run(1);
    s.scene.still = false;
    s.scene.fadeFrom = Number.NEGATIVE_INFINITY; // what the engine sets when it starts moving again
    s.run(1);
    expect(s.scene.drawn).toBeGreaterThan(400);
    expect(Math.max(...s.ctx.rects.map((r) => r.alpha))).toBeGreaterThan(0.9);
  });
});

describe("photos bring a few more stars with them", () => {
  it("draws them over a photo that is showing, and none once it has faded", () => {
    const s = stage();
    s.scene.focus = [];
    s.scene.railCentres = [];
    s.run(200); // faded in, at the top: the header's photo is at full strength
    const withPhoto = s.scene.drawn;
    s.scene.photos = [];
    s.run(1);
    expect(withPhoto - s.scene.drawn).toBeGreaterThan(40); // most of its 70 are in the window
    expect(withPhoto - s.scene.drawn).toBeLessThanOrEqual(70);
  });
});

describe("reduced motion: one settled frame, final states", () => {
  it("draws the same frame however the pointer and the page move, and steps nothing", () => {
    const s = stage(true);
    s.run(1);
    const first = JSON.stringify(s.ctx.rects);
    const dustBefore = Array.from(s.scene.dust.x.slice(0, 50));
    Object.assign(s.scene.signals, { scrollY: 2400, pointerOn: true, pointerX: 1440, pointerY: 0 });
    s.run(1);
    expect(JSON.stringify(s.ctx.rects)).toBe(first);
    expect(Array.from(s.scene.dust.x.slice(0, 50))).toEqual(dustBefore);
    expect([s.scene.signals.leanX.x, s.scene.signals.leanY.x]).toEqual([0, 0]);
  });

  it("has no twinkle, no shooting star, no constellation, no rail, no stretch; it is fully faded in", () => {
    const s = stage(true);
    s.scene.signals.scrollY = 1300;
    s.scene.time = 30; // a shooting star would be due by now
    s.run(3);
    expect(s.ctx.lines).toHaveLength(0);
    expect(s.actives).toEqual([]);
    expect(s.scene.shooting.live).toBeNull();
    expect(Math.max(...s.ctx.rects.filter((r) => r.fill.startsWith("d")).map((r) => r.h))).toBeLessThanOrEqual(2);
    expect(s.scene.drawn).toBeGreaterThan(400);
  });

  it("photos take their final values and reveals are shown", () => {
    const s = stage(true);
    s.scene.signals.scrollY = 900;
    s.run(1);
    expect(s.poses[0]).toEqual({ x: 0, y: 0, scale: 1, rotate: 0, opacity: 0.16 });
    expect(s.poses[1]).toMatchObject({ x: 0, scale: 1, rotate: 0, opacity: 0.16 });
    expect(s.reveals.get(9)).toBe(1);
  });

  it("the working state is recorded and nothing moves", () => {
    const s = stage(true);
    s.run(1);
    const first = JSON.stringify(s.ctx.rects);
    s.scene.work = nextWork(s.scene.work, "sent", record(300, 200, 600, 60), s.scene.time);
    s.run(1);
    expect(s.scene.work.state).toBe("sent");
    expect(JSON.stringify(s.ctx.rects)).toBe(first);
  });

  it("uses the dust budget's share of the window, at rest where the seed put it", () => {
    const s = stage(true);
    s.run(1);
    expect(s.ctx.rects.filter((r) => r.fill.startsWith("d")).length).toBe(Math.min(DUST.max, Math.round((1440 * 900) / DUST.area)));
  });
});

describe("the arrival at Nebula (MOTION.md §9a)", () => {
  // The composer at 1440 × 900 on /nebula, in page coordinates (the page is not scrolled).
  const BAR = () => record(506, 375, 712, 138);
  const CX = 506 + 356;
  const CY = 375 + 69;
  const norm = (x: number, y: number, m: number) => Math.max(Math.abs(x - CX) / (356 + m), Math.abs(y - CY) / (69 + m));

  it("turns the dust to a ring on the bar within `scene`, turns the field at most 3°, then lets the dust go and settles", () => {
    const s = stage();
    s.scene.focus = [];
    s.run(20);
    const n = Math.min(s.scene.dust.n, Math.round((1440 * 900) / DUST.area));
    s.scene.arrival = createArrival(BAR(), s.scene.dust.n, s.scene.time);
    s.run(1);
    const from = { x: Float32Array.from(s.scene.arrival!.fromX), y: Float32Array.from(s.scene.arrival!.fromY) };
    let most = 0;
    // `scene` is 700 ms: 42 frames at 60 Hz, and one to spare.
    for (let i = 0; i < 43; i++) {
      s.run(1);
      most = Math.max(most, Math.abs(s.scene.arrival!.turn.x));
      expect(s.busy).toBe(true);
    }
    expect(s.scene.arrival!.phase).toBe("settle");
    expect(most).toBeLessThanOrEqual((3 * Math.PI) / 180 + 1e-9);
    expect(most).toBeGreaterThan((2.9 * Math.PI) / 180);
    // Every point that started outside the ring is on it.
    let onRing = 0;
    for (let i = 0; i < n; i++) {
      const m = ringMargin(s.scene.dust.margin[i]!);
      if (norm(from.x[i]!, from.y[i]!, m) <= 1) continue;
      expect(norm(s.scene.dust.x[i]!, s.scene.dust.y[i]!, m)).toBeCloseTo(1, 2);
      onRing++;
    }
    expect(onRing).toBeGreaterThan(n * 0.8);
    // Let go: the dust drifts from the ring, the field settles back, and the arrival ends.
    s.run(240);
    expect(s.scene.arrival).toBeNull();
  });

  it("the field turns about the bar's centre: a star there stays put, one 500 px away moves under 27 px", () => {
    const field = buildField(7, 400);
    const pose: FieldPose = { viewW: 1440, viewH: 900, dpr: 1, scroll: 0, leanX: 0, leanY: 0, travel: 0, progress: 0, time: 0, twinkle: false, fade: 1 };
    const turn = (SWIRL.fieldTurn * Math.PI) / 180;
    const spin = { x: CX, y: CY, cos: Math.cos(turn), sin: Math.sin(turn), zoom: 1 };
    const at: [number, number] = [0, 0];
    let checked = 0;
    for (let i = 0; i < field.n; i++) {
      if (!placeStar(field, i, pose, at)) continue;
      const [x, y] = at;
      placeStar(field, i, { ...pose, spin }, at);
      const d = Math.hypot(x - CX, y - CY);
      const moved = Math.hypot(at[0] - x, at[1] - y);
      // A turn of θ moves a star d·2·sin(θ/2): nothing at the centre, under 27 px 500 px away.
      expect(moved).toBeCloseTo(d * 2 * Math.sin(turn / 2), 3);
      if (d <= 500) expect(moved).toBeLessThan(27);
      checked++;
    }
    expect(checked).toBeGreaterThan(50);
  });

  it("under reduced motion there is no galaxy: the arrival is dropped on the first frame", () => {
    const s = stage(true);
    s.scene.arrival = createArrival(BAR(), s.scene.dust.n, s.scene.time);
    s.run(1);
    expect(s.scene.arrival).toBeNull();
  });

  it("a bar that never gets a box is given up after a second, and the dust carries on", () => {
    const s = stage();
    const bar = BAR();
    bar.has = false;
    s.scene.arrival = createArrival(bar, s.scene.dust.n, s.scene.time);
    s.run(30);
    expect(s.scene.arrival).not.toBeNull();
    s.run(40);
    expect(s.scene.arrival).toBeNull();
  });
});
