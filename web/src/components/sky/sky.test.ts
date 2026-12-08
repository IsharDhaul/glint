import { describe, expect, it } from "vitest";
import { type Act, actRange, PHOTO, photoEnvelope, photoFrame, photoPose, type PhotoPose, photoRate, type PoseInput } from "@/components/sky/acts";
import { PHOTO_DEPTH } from "@/components/sky/draw/field";
import { chooseFocus, FOCUS, type FocusCandidate, type FocusView, pull } from "@/components/sky/focus";
import { canvasRatio, canvasSize, createQuality, createStats, dustShare, followsPointer, isSoftwareRenderer, MAX_CANVAS_PIXELS, QUALITY, recordFrame, standsStill, stepQuality } from "@/components/sky/quality";
import { DONE_SECONDS, IDLE_WORK, lostWork, nextWork, releaseWork, settleWork, SKY_WORK, streamingFor, workLeads, workOrbit, workTight, type WorkState } from "@/components/sky/work";

// ------------------------------------------------------------------ focus choice

const VIEW: FocusView = { scrollY: 0, viewW: 1440, viewH: 900, pointerX: 0, pointerY: 0, pointerOn: false };
const box = (id: number, x: number, y: number, w = 400, h = 300, focused = false): FocusCandidate => ({ id, box: { x, y, w, h }, has: true, focused });

describe("focus choice (MOTION.md §10: hovered first, else nearest the centre, else none)", () => {
  const centre = box(1, 100, 260); // centred on the eye line (46% of 900 = 414)
  const low = box(2, 700, 560);

  it("with no pointer, the box nearest the centre line is active", () => {
    expect(chooseFocus([low, centre], VIEW)?.id).toBe(1);
    expect(pull(260, 300, 900)).toBeCloseTo(1, 1);
  });

  it("hover beats centre", () => {
    expect(chooseFocus([centre, low], { ...VIEW, pointerOn: true, pointerX: 800, pointerY: 600 })?.id).toBe(2);
  });

  it("a pointer over nothing leaves the centre choice", () => {
    expect(chooseFocus([centre, low], { ...VIEW, pointerOn: true, pointerX: 1300, pointerY: 50 })?.id).toBe(1);
  });

  it("keyboard focus inside a box counts as hover, and a real hover still wins", () => {
    const focused = { ...low, focused: true };
    expect(chooseFocus([centre, focused], VIEW)?.id).toBe(2);
    expect(chooseFocus([centre, focused], { ...VIEW, pointerOn: true, pointerX: 200, pointerY: 300 })?.id).toBe(1);
  });

  it("none when nothing is near", () => {
    expect(chooseFocus([], VIEW)).toBeNull();
    // Just inside the bottom of the window: in view, but too far from the centre line to pull.
    expect(chooseFocus([box(3, 100, 880, 400, 600)], VIEW)).toBeNull();
    // Off screen entirely, above and below.
    expect(chooseFocus([box(4, 100, -900), box(5, 100, 2000)], VIEW)).toBeNull();
    // Not measured yet.
    expect(chooseFocus([{ ...centre, has: false }], VIEW)).toBeNull();
  });

  it("an off-screen box is never chosen, even under the pointer's coordinates or with focus", () => {
    const above = box(6, 100, -700, 400, 300, true);
    expect(chooseFocus([above], { ...VIEW, pointerOn: true, pointerX: 200, pointerY: -600 })).toBeNull();
  });

  it("boxes are in page coordinates: scrolling changes which one is nearest", () => {
    const a = box(1, 100, 300);
    const b = box(2, 100, 1300);
    expect(chooseFocus([a, b], VIEW)?.id).toBe(1);
    expect(chooseFocus([a, b], { ...VIEW, scrollY: 1000 })?.id).toBe(2);
    expect(chooseFocus([a, b], { ...VIEW, scrollY: 0 })?.id).toBe(1); // and back
  });

  it("of two nested boxes under the pointer, the smaller is chosen", () => {
    const outer = box(1, 100, 100, 1000, 700);
    const inner = box(2, 300, 300, 200, 150);
    expect(chooseFocus([outer, inner], { ...VIEW, pointerOn: true, pointerX: 350, pointerY: 350 })?.id).toBe(2);
  });

  it("the current choice holds on a near tie, so two boxes do not flicker", () => {
    const a = box(1, 100, 414 - 150 - 20);
    const b = box(2, 800, 414 - 150 + 20);
    expect(chooseFocus([a, b], VIEW, 1)?.id).toBe(1);
    expect(chooseFocus([a, b], VIEW, 2)?.id).toBe(2);
    expect(FOCUS.sticky).toBeGreaterThan(0);
  });
});

// ------------------------------------------------------------------ acts and photo poses

const act = (over: Partial<Act> = {}): Act => ({ id: "a", kind: "section", photo: "orion", side: "left", strength: 0.16, mirror: false, turn: 1, rate: 0.6, box: { x: 0, y: 2000, w: 1440, h: 800 }, has: true, ...over });
const input = (over: Partial<PoseInput> = {}): PoseInput => ({ scroll: 0, leanX: 0, leanY: 0, viewH: 900, time: 0, ...over });
const blank = (): PhotoPose => ({ x: 0, y: 0, scale: 1, rotate: 0, opacity: 0 });

describe("acts and photos (MOTION.md §4 and §5)", () => {
  const header = act({ id: "hero", kind: "header", side: "top", photo: "cliffs", rate: 0.55, box: { x: 0, y: 0, w: 1440, h: 700 } });

  it("photo layers move by 0.55 to 0.66 of the scroll; the header's is furthest back", () => {
    const rates = [0, 1, 2, 3, 4, 5, 6].map(photoRate);
    expect(rates[0]).toBe(0.55);
    expect(Math.min(...rates)).toBe(PHOTO_DEPTH.scrollMin);
    expect(Math.max(...rates)).toBe(PHOTO_DEPTH.scrollMax);
  });

  it("a header's act is the scroll that takes it off the top; a section's runs from entering to leaving", () => {
    expect(actRange(header, 900)).toEqual({ id: "hero", start: 0, end: 700 });
    expect(actRange(act(), 900)).toEqual({ id: "a", start: 1100, end: 2800 });
    expect(actRange(act({ box: { x: 0, y: 300, w: 10, h: 200 } }), 900).start).toBe(0);
  });

  it("the header's photo is at full strength at the top and gone by the end of its act", () => {
    const frame = photoFrame(header, 1440, 900);
    expect(photoPose(header, frame, input(), false, 0, blank()).opacity).toBeCloseTo(0.16, 6);
    expect(photoPose(header, frame, input({ scroll: 350 }), false, 0, blank()).opacity).toBeCloseTo(0.08, 6);
    expect(photoPose(header, frame, input({ scroll: 700 }), false, 0, blank()).opacity).toBe(0);
    expect(photoPose(header, frame, input({ scroll: 5000 }), false, 0, blank()).opacity).toBe(0);
  });

  it("a section's photo fades in over the first 40% of its act, holds, and fades out", () => {
    expect([0, 0.2, 0.4, 0.6, 0.72, 0.86, 1].map((p) => +photoEnvelope("section", p).toFixed(3))).toEqual([0, 0.5, 1, 1, 1, 0.5, 0]);
    expect(PHOTO.fadeIn).toBe(0.4);
  });

  it("strength defaults to 0.14 on data pages; the home page passes 0.16", () => {
    expect(PHOTO.strength).toBe(0.14);
    expect(PHOTO.home).toBe(0.16);
  });

  it("stays inside the amplitude caps: lean 40 px, scale 1 to 1.08, turn 1.5°, breath 1.2%", () => {
    const a = act();
    const frame = photoFrame(a, 1440, 900);
    let maxScale = 0;
    let minScale = 9;
    let maxTurn = 0;
    for (let scroll = 0; scroll <= 4000; scroll += 50) {
      for (const time of [0, 6.25, 12.5, 18.75]) {
        const p = photoPose(a, frame, input({ scroll, time, leanX: 0.5, leanY: -0.5 }), false, 1, blank());
        const rest = photoPose(a, frame, input({ scroll, time }), false, 1, blank());
        expect(p.x - rest.x).toBeCloseTo(40, 6);
        expect(p.y - rest.y).toBeCloseTo(-40, 6);
        maxScale = Math.max(maxScale, p.scale);
        minScale = Math.min(minScale, p.scale);
        maxTurn = Math.max(maxTurn, Math.abs(p.rotate));
      }
    }
    expect(maxScale).toBeLessThanOrEqual(1.08 * 1.012 + 1e-9);
    expect(minScale).toBeGreaterThanOrEqual(1 - 0.012 - 1e-9);
    expect(maxTurn).toBe(1.5);
    // A band across the window never turns: its corners would show.
    expect(photoPose(header, photoFrame(header, 1440, 900), input({ scroll: 600 }), false, 0, blank()).rotate).toBe(0);
  });

  it("moves `rate` px for each px of scroll, and is over its act when the act is centred in the window", () => {
    const a = act();
    const frame = photoFrame(a, 1440, 900);
    const centred = a.box.y + a.box.h / 2 - 450;
    const there = photoPose(a, frame, input({ scroll: centred }), false, 1, blank());
    expect(there.y + frame.height / 2).toBeCloseTo(450, 6); // the layer's centre is the window's centre
    const later = photoPose(a, frame, input({ scroll: centred + 100 }), false, 1, blank());
    expect(there.y - later.y).toBeCloseTo(60, 6);
  });

  it("scrolling back reverses it: the same scroll always gives the same pose", () => {
    const a = act();
    const frame = photoFrame(a, 1440, 900);
    const down = [1200, 1900, 2600].map((scroll) => ({ ...photoPose(a, frame, input({ scroll }), false, 1, blank()) }));
    const up = [2600, 1900, 1200].map((scroll) => ({ ...photoPose(a, frame, input({ scroll }), false, 1, blank()) })).reverse();
    expect(up).toEqual(down);
  });

  it("reduced motion returns final values: in place over its act, full strength, no lean, no growth, no turn", () => {
    const a = act();
    const frame = photoFrame(a, 1440, 900);
    for (const scroll of [0, 1500, 4000]) {
      const p = photoPose(a, frame, input({ scroll, leanX: 0.5, leanY: 0.5, time: 7 }), true, 1, blank());
      expect(p).toEqual({ x: 0, y: a.box.y + a.box.h / 2 - frame.height / 2, scale: 1, rotate: 0, opacity: 0.16 });
    }
    expect(photoPose(header, photoFrame(header, 1440, 900), input({ scroll: 900 }), true, 0, blank())).toEqual({ x: 0, y: 0, scale: 1, rotate: 0, opacity: 0.16 });
  });

  it("an act that has not been measured shows no photo", () => {
    const a = act({ has: false });
    expect(photoPose(a, photoFrame(a, 1440, 900), input({ scroll: 2000 }), false, 0, blank()).opacity).toBe(0);
    expect(photoPose(a, photoFrame(a, 1440, 900), input(), true, 0, blank()).opacity).toBe(0);
  });

  it("a band takes exactly the box of the still photo it replaces; a side photo takes about three fifths", () => {
    // Same box as components/ui/Backdrop's photo (the band itself), so the hand-over is not seen.
    expect(photoFrame(header, 1440, 900)).toEqual({ left: 0, width: 1440, height: 700 });
    expect(photoFrame(act({ kind: "header", side: "top", box: { x: 0, y: 28, w: 1440, h: 264 } }), 1440, 900)).toEqual({ left: 0, width: 1440, height: 264 });
    const side = photoFrame(act({ side: "right" }), 1440, 900);
    expect(side.width).toBeCloseTo(1440 * 0.62, 0);
    expect(side.left + side.width).toBeGreaterThan(1440);
    expect(photoFrame(act({ side: "left" }), 390, 800).width).toBeGreaterThan(390);
  });
});

// ------------------------------------------------------------------ Nebula at work

type W = WorkState<string>;
const idle = IDLE_WORK as W;

describe("useSky().setWork: the contract in docs/decisions/WT-58.md", () => {
  it("has the five states", () => {
    expect(SKY_WORK).toEqual(["idle", "sent", "streaming", "done", "failed"]);
  });

  it("sent: dust tightens to the target over `slow`, and orbit speed doubles", () => {
    const sent = nextWork(idle, "sent", "prompt", 10);
    expect(sent).toMatchObject({ state: "sent", target: "prompt", since: 10 });
    expect(workTight(sent, 10)).toBe(0);
    expect(workTight(sent, 10.2)).toBeGreaterThan(0.5);
    expect(workTight(sent, 10.4)).toBe(1);
    expect(workOrbit(sent, 10)).toBe(1);
    expect(workOrbit(sent, 10.4)).toBe(2);
    expect(workLeads(sent)).toBe(true);
  });

  it("streaming keeps the last target when none is given, and does not restart the tightening", () => {
    const sent = nextWork(idle, "sent", "prompt", 10);
    const streaming = nextWork(sent, "streaming", undefined, 11);
    expect(streaming).toMatchObject({ state: "streaming", target: "prompt", since: 11, tightSince: 10 });
    expect(workTight(streaming, 11)).toBe(1);
    expect(streamingFor(streaming, 14)).toBe(3);
    expect(streamingFor(sent, 14)).toBe(-1);
  });

  it("sent and streaming with no target ever given do nothing", () => {
    expect(nextWork(idle, "sent", undefined, 1)).toBe(idle);
    expect(nextWork(idle, "streaming", undefined, 1)).toBe(idle);
    expect(nextWork(idle, "sent", null, 1)).toBe(idle); // a ref whose element has gone counts as no target
    const done = nextWork(idle, "done", "result", 1);
    expect(nextWork(done, "streaming", undefined, 2)).toBe(done); // done's result is not a prompt bar
  });

  it("the last call wins", () => {
    let w = nextWork(idle, "sent", "a", 1);
    w = nextWork(w, "sent", "b", 2);
    expect(w).toMatchObject({ target: "b", since: 2, tightSince: 2 });
    w = nextWork(w, "idle", undefined, 3);
    expect(w).toMatchObject({ state: "idle", target: null });
    expect(workLeads(w)).toBe(false);
  });

  it("done: dust releases toward the result, then the sky returns to idle by itself after `scene`", () => {
    const streaming = nextWork(nextWork(idle, "sent", "prompt", 1), "streaming", undefined, 2);
    const done = nextWork(streaming, "done", "result", 5);
    expect(done).toMatchObject({ state: "done", target: "result", since: 5 });
    expect(workTight(done, 5.1)).toBe(0); // released: no longer tight
    expect(workLeads(done)).toBe(true);
    expect(DONE_SECONDS).toBe(0.7);
    expect(settleWork(done, 5.69)).toBe(done);
    const after = settleWork(done, 5.7);
    expect(after).toMatchObject({ state: "idle", target: "result", held: true });
    // The result stays pointed at until something else is chosen; it no longer outranks the registry.
    expect(workLeads(after)).toBe(false);
    expect(releaseWork(after, 6)).toMatchObject({ state: "idle", target: null, held: false });
  });

  it("done with no target just lets go", () => {
    const done = nextWork(nextWork(idle, "sent", "prompt", 1), "done", undefined, 2);
    expect(done.target).toBeNull();
    expect(settleWork(done, 3)).toMatchObject({ state: "idle", target: null, held: false });
  });

  it("failed: dust returns to drift, with no target and nothing tight", () => {
    const failed = nextWork(nextWork(idle, "sent", "prompt", 1), "failed", "ignored", 2);
    expect(failed).toMatchObject({ state: "failed", target: null });
    expect(workTight(failed, 2.4)).toBe(0);
    expect(workOrbit(failed, 2.4)).toBe(1);
    expect(workLeads(failed)).toBe(false);
  });

  it("a target whose element has gone counts as no target: the sky returns to idle", () => {
    const streaming = nextWork(nextWork(idle, "sent", "prompt", 1), "streaming", undefined, 2);
    expect(lostWork(streaming, false, 3)).toBe(streaming);
    expect(lostWork(streaming, true, 3)).toMatchObject({ state: "idle", target: null, held: false });
    const held = settleWork(nextWork(idle, "done", "result", 1), 2);
    expect(lostWork(held, true, 3)).toMatchObject({ state: "idle", target: null, held: false });
    expect(lostWork(idle, true, 3)).toBe(idle); // nothing to lose
  });

  it("idle ignores a target", () => {
    expect(nextWork(idle, "idle", "x", 1).target).toBeNull();
  });
});

// ------------------------------------------------------------------ budgets and the slow-device step-down

describe("slow device (MOTION.md §11)", () => {
  it("20 frames in a row over 24 ms halve the dust; again: pointer follow stops; again: a still sky", () => {
    const q = createQuality();
    const slow = (n: number) => {
      let changed = 0;
      for (let i = 0; i < n; i++) if (stepQuality(q, 30)) changed++;
      return changed;
    };
    expect(slow(19)).toBe(0);
    expect(q.level).toBe(0);
    expect(slow(1)).toBe(1);
    expect([q.level, dustShare(q.level), followsPointer(q.level), standsStill(q.level)]).toEqual([1, 0.5, true, false]);
    slow(20);
    expect([q.level, dustShare(q.level), followsPointer(q.level), standsStill(q.level)]).toEqual([2, 0.5, false, false]);
    slow(20);
    expect([q.level, standsStill(q.level)]).toEqual([3, true]);
    slow(200);
    expect(q.level).toBe(3);
  });

  it("the run must be unbroken: one good frame starts the count again", () => {
    const q = createQuality();
    for (let i = 0; i < 19; i++) stepQuality(q, 30);
    stepQuality(q, 16);
    for (let i = 0; i < 19; i++) stepQuality(q, 30);
    expect(q.level).toBe(0);
    expect(QUALITY).toMatchObject({ slowMs: 24, run: 20 });
  });

  it("a pause (a hidden tab) is not a slow frame", () => {
    const q = createQuality();
    for (let i = 0; i < 19; i++) stepQuality(q, 30);
    stepQuality(q, 5000);
    stepQuality(q, 30);
    expect(q).toEqual({ level: 0, slow: 1 });
  });

  it("a browser that draws in software starts still; an unknown renderer is taken as hardware", () => {
    for (const name of ["ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)", "llvmpipe (LLVM 15.0.7, 256 bits)", "Software Rasterizer", "Microsoft Basic Render Driver", "softpipe"]) {
      expect(isSoftwareRenderer(name)).toBe(true);
    }
    for (const name of ["ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)", "Apple GPU", "ANGLE (Intel, Intel(R) Iris(TM) Plus Graphics 655, OpenGL 4.1)", "Mesa Intel(R) UHD Graphics 620", "NVIDIA GeForce RTX 3060/PCIe/SSE2", "", null, undefined]) {
      expect(isSoftwareRenderer(name)).toBe(false);
    }
  });

  it("the canvas is 4.6 M pixels at most: the ratio drops before the count", () => {
    expect(MAX_CANVAS_PIXELS).toBe(4.6e6);
    // The real backing store, in whole pixels: what the canvas element is given.
    const at = (w: number, h: number, dpr: number) => {
      const r = canvasRatio(w, h, dpr);
      const [bw, bh] = canvasSize(w, h, r);
      return { r, px: bw * bh };
    };
    expect(at(1280, 800, 2)).toEqual({ r: 2, px: 4096000 });
    expect(at(1440, 900, 2).r).toBeLessThan(2);
    expect(at(1440, 900, 2).r).toBeGreaterThan(1.88);
    expect(at(1440, 900, 1).r).toBe(1);
    expect(at(390, 844, 3).r).toBe(2); // capped at 2
    // Never over the budget, whatever the window: the reference laptop, 4K, odd sizes.
    for (const [w, h] of [[1440, 900], [2560, 1440], [3840, 2160], [1512, 982], [1728, 1117], [1367, 911], [5120, 1440]] as const) {
      for (const dpr of [1, 1.25, 1.5, 2, 3]) expect(at(w, h, dpr).px).toBeLessThanOrEqual(MAX_CANVAS_PIXELS);
    }
  });

  it("frame stats keep the average and the worst", () => {
    const stats = createStats();
    for (const ms of [1, 2, 6, 3]) recordFrame(stats, ms);
    expect(stats).toEqual({ frames: 4, sum: 12, max: 6, last: 3 });
  });
});
