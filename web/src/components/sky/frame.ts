// One frame of the sky (docs/design/MOTION.md §3): "One requestAnimationFrame loop owns the canvas."
// runFrame is that loop's body. It reads the scene (plain numbers and cached boxes), steps the
// springs and the dust, draws the canvas and hands the DOM layers their poses through `sinks`.
//
// It reads no layout and sets no React state: everything it knows about an element is a box some
// observer measured earlier (lib/motion/boxes). components/sky/frame.test.ts fails if that changes.

import { type Box, toViewBox, type Watched } from "@/lib/motion/boxes";
import { revealProgress } from "@/lib/motion/reveal";
import { pageProgress, settleSignals, type SignalStore, stepSignals } from "@/lib/motion/signals";
import { bezierAt, clamp, lerp, MAX_DT, type SpringState, stepSpring, type Tween, tweenAt } from "@/lib/motion/spring";
import { AMBIENT, CURVE, DURATION, SPRING } from "@/lib/motion/tokens";
import { type Act, type PhotoFrame, type PhotoPose, photoPose } from "@/components/sky/acts";
import { CONSTELLATION, constellationPoints, drawConstellation, drawLapPoint, drawProgress } from "@/components/sky/draw/constellation";
import { buildDust, type Dust, DUST, drawDust, placeDust, stepDust } from "@/components/sky/draw/dust";
import { buildCluster, buildField, type Cluster, type Field, FIELD, type FieldPose, type FieldSpin, starCount } from "@/components/sky/draw/field";
import { drawRail, railPosition } from "@/components/sky/draw/rail";
import { fieldSwirl, swirlDust, swirlProgress } from "@/components/sky/draw/swirl";
import { byTint, createShootingStars, type Ctx, drawCluster, drawShootingStar, drawStars, type Palette, type ShootingStars, stepShootingStars } from "@/components/sky/draw/stars";
import { chooseFocus, type FocusCandidate } from "@/components/sky/focus";
import { createQuality, dustShare, followsPointer, type Quality, standsStill, stepQuality } from "@/components/sky/quality";
import { IDLE_WORK, lostWork, releaseWork, settleWork, streamingFor, workLeads, workOrbit, workTight, type WorkState } from "@/components/sky/work";

/** A registered focus box: the cached record, and whether keyboard focus is inside it. */
export interface FocusEntry extends FocusCandidate {
  record: Watched;
  /** Counts toward the rail (one star per exhibit). */
  rail: boolean;
}

/** A <Reveal> on the motion-value path: where it is, and how far it has to travel. */
export interface RevealEntry {
  record: Watched;
  /** Px of scroll from entering to shown; 0 when it does not scrub. */
  reach: number;
  /** The last progress handed to the sink, so an unchanged value is not written again. */
  last: number;
  id: number;
}

/** A photo layer: its act, the frame its element was given, and the last pose written. */
export interface PhotoLayer {
  act: Act;
  frame: PhotoFrame;
  pose: PhotoPose;
}

/** Where a frame's results for DOM layers go. The provider wires these to motion values. */
export interface Sinks {
  photo(index: number, pose: PhotoPose): void;
  reveal(id: number, progress: number): void;
  /** Called when the box the sky points at changes (not every frame). */
  active(id: number | null): void;
}

/**
 * The arrival at Nebula (MOTION.md §9a): the dust turns round the bar for `scene`, then goes free;
 * the field turns with it and settles back on the `settle` spring. Started by the engine (arrive).
 */
export interface ArrivalSky {
  /** The composer's bar, as an observer measured it. */
  target: Watched;
  /** The sky's clock when the galaxy began: -1 until the bar has a box. */
  at: number;
  /** When it was asked for: a bar that never gets a box is given up after ARRIVAL_WAIT. */
  asked: number;
  phase: "swirl" | "settle";
  /** Where each dust point was when the galaxy began. */
  fromX: Float32Array;
  fromY: Float32Array;
  /** The field's turn (radians) and dolly, on their way back after the galaxy. */
  turn: SpringState;
  zoom: SpringState;
}

/** Seconds an arrival waits for its bar's first box before it is dropped. */
export const ARRIVAL_WAIT = 1;

/** A new arrival for a bar, asked for at `now` (the sky's clock), for a dust of `n` points. */
export function createArrival(target: Watched, n: number, now: number): ArrivalSky {
  return { target, at: -1, asked: now, phase: "swirl", fromX: new Float32Array(n), fromY: new Float32Array(n), turn: { x: 0, v: 0 }, zoom: { x: 1, v: 0 } };
}

/** Everything a frame reads and writes. Built by the provider; mutated in place. */
export interface Scene {
  signals: SignalStore;
  /** The canvas: CSS size and backing-store ratio. */
  viewW: number;
  viewH: number;
  dpr: number;
  field: Field;
  starTints: readonly Uint16Array[];
  stars: number;
  /** The extra stars inside each photo. */
  cluster: Cluster;
  dust: Dust;
  dustTints: readonly Uint16Array[];
  palette: Palette;
  /** The sky's clock, seconds: advances by each frame's dt, so a pause does not jump it. */
  time: number;
  /** performance.now() at the previous frame, or -1 before the first. */
  last: number;
  /** A route change's shift (MOTION.md §8), eased along the standard curve. */
  travel: Tween;
  /**
   * Scroll the star field carries over from pages already left, px. The sky is one continuous
   * space: a route change swaps the page and its scroll position, and the field stays where it was.
   */
  fieldScroll: number;
  /** The dolly a route change started from, and when: the field eases to the new page's over `slow`. */
  dollyFrom: number;
  dollyAt: number;
  /** The sky's clock time its fade-in began. */
  fadeFrom: number;
  focus: FocusEntry[];
  /** The rail's stops: page-coordinate centres of the focus boxes on the rail, top to bottom. */
  railCentres: number[];
  active: FocusEntry | null;
  /** Seconds when `active` was chosen, and the one before it with when it was left. */
  activeSince: number;
  previous: FocusEntry | null;
  previousLeft: number;
  /** How much of the previous constellation was drawn when it was left. */
  previousProgress: number;
  work: WorkState<Watched>;
  /** Laps round the target's edge so far. */
  orbit: number;
  /** scrollY when the dust last stepped: how far the page moved since. */
  dustScrollY: number;
  shooting: ShootingStars;
  quality: Quality;
  /** The sky's clock time from which slow frames count: a page still loading is not a slow device. */
  qualityFrom: number;
  photos: PhotoLayer[];
  reveals: RevealEntry[];
  /** Reduced motion: one settled frame, final states. */
  still: boolean;
  /** Stars drawn last frame, for the debug handle. */
  drawn: number;
  /** The arrival at Nebula, while it lasts. */
  arrival: ArrivalSky | null;
}

/** A scene with nothing registered: the field and the dust built from their seeds, everything at rest. */
export function createScene(signals: SignalStore, loadGrace = 0): Scene {
  const field = buildField();
  const dust = buildDust();
  return {
    signals,
    viewW: 0,
    viewH: 0,
    dpr: 1,
    field,
    starTints: byTint(field.tint),
    stars: 0,
    cluster: buildCluster(),
    dust,
    dustTints: byTint(dust.tint),
    palette: { stars: ["", "", "", ""], dust: ["", "", "", ""], line: "", lit: "" },
    time: 0,
    last: -1,
    travel: { from: 0, to: 0, at: 0, dur: 0 },
    fieldScroll: 0,
    dollyFrom: 0,
    dollyAt: Number.NEGATIVE_INFINITY,
    fadeFrom: 0,
    focus: [],
    railCentres: [],
    active: null,
    activeSince: 0,
    previous: null,
    previousLeft: 0,
    previousProgress: 0,
    work: IDLE_WORK,
    orbit: 0,
    dustScrollY: 0,
    shooting: createShootingStars(FIELD.seed + 1),
    quality: createQuality(),
    qualityFrom: loadGrace,
    photos: [],
    reveals: [],
    still: false,
    drawn: 0,
    arrival: null,
  };
}

/** Give the scene its canvas size: the star count for the width, and the dust back at its seeded places. */
export function sizeScene(scene: Scene, width: number, height: number, dpr: number): void {
  const moved = scene.viewW !== width || scene.viewH !== height;
  scene.viewW = width;
  scene.viewH = height;
  scene.dpr = dpr;
  scene.stars = starCount(width);
  if (moved) placeDust(scene.dust, width, height);
}

const view: Box = { x: 0, y: 0, w: 0, h: 0 };
const points: number[] = new Array<number>(CONSTELLATION.points * 2).fill(0);
const pose: FieldPose = { viewW: 0, viewH: 0, dpr: 1, scroll: 0, leanX: 0, leanY: 0, travel: 0, progress: 0, time: 0, twinkle: true, fade: 1, spin: null };
const spin: FieldSpin = { x: 0, y: 0, cos: 1, sin: 0, zoom: 1 };
const arrivalBox: Box = { x: 0, y: 0, w: 0, h: 0 };

/**
 * The arrival this frame: where the galaxy is (its progress, or -1 once it has let the dust go),
 * the bar's box in the window, and the field's turn written into `spin`. Steps the settle springs
 * and ends the arrival when they rest. Reads only the cached box.
 */
function stepArrival(scene: Scene, time: number, dt: number, still: boolean): { progress: number; box: Box | null } {
  const arr = scene.arrival;
  if (!arr) return { progress: -1, box: null };
  if (still) {
    scene.arrival = null;
    return { progress: -1, box: null };
  }
  if (!arr.target.has) {
    // Its bar went (or never came): nothing to turn round.
    if (arr.at >= 0 || time - arr.asked > ARRIVAL_WAIT) scene.arrival = null;
    return { progress: -1, box: null };
  }
  const box = toViewBox(arr.target.box, scene.signals.scrollY, arrivalBox);
  if (arr.at < 0) {
    arr.at = time;
    arr.fromX.set(scene.dust.x);
    arr.fromY.set(scene.dust.y);
  }
  let progress = -1;
  if (arr.phase === "swirl") {
    progress = swirlProgress(time - arr.at, false);
    const f = fieldSwirl(progress);
    arr.turn.x = f.turn;
    arr.turn.v = 0;
    arr.zoom.x = f.zoom;
    arr.zoom.v = 0;
    if (progress >= 1) arr.phase = "settle";
  } else {
    const turning = stepSpring(arr.turn, 0, SPRING.settle, dt, 1e-5);
    const zooming = stepSpring(arr.zoom, 1, SPRING.settle, dt, 1e-5);
    if (!turning && !zooming) scene.arrival = null;
  }
  spin.x = box.x + box.w / 2;
  spin.y = box.y + box.h / 2;
  spin.cos = Math.cos(arr.turn.x);
  spin.sin = Math.sin(arr.turn.x);
  spin.zoom = arr.zoom.x;
  return { progress, box };
}

/** The sky fades in behind the content over `ambient` (MOTION.md §1 rule 4). `since`: seconds since it began. */
export function skyFade(since: number, still: boolean): number {
  if (still) return 1;
  const x = clamp(since / (AMBIENT.skyFadeIn / 1000), 0, 1);
  return 1 - Math.pow(1 - x, 3);
}

/**
 * The dolly this frame, 0 to 1: the page's progress, except just after a route change, when it
 * eases from where the last page left it over `slow` (the field never jumps).
 */
export function dollyProgress(scene: Pick<Scene, "dollyFrom" | "dollyAt" | "signals">, time: number): number {
  const { signals } = scene;
  const target = pageProgress(signals.scroll.x, signals.pageH, signals.viewH);
  const t = (time - scene.dollyAt) / (DURATION.slow / 1000);
  return t >= 1 ? target : lerp(scene.dollyFrom, target, bezierAt(CURVE.standard, clamp(t, 0, 1)));
}

/** The pose the stars were last drawn at: the debug handle places a star with it, as the canvas did. */
export const lastPose = (): FieldPose => pose;

/** The box the sky points at this frame: the working target while Nebula works, else the focus choice. */
function choose(scene: Scene): { entry: FocusEntry | null; target: Watched | null } {
  const { signals, work } = scene;
  if (workLeads(work) && work.target?.has) return { entry: null, target: work.target };
  const entry = chooseFocus(scene.focus, signals, scene.active?.id ?? null);
  if (entry) return { entry, target: entry.record };
  // After `done` the result stays pointed at until something else is chosen or it leaves the window.
  if (work.held && work.target?.has && work.target.seen) return { entry: null, target: work.target };
  return { entry: null, target: null };
}

/**
 * One frame. `now` is performance.now(). `gapMs` is the time since the display's previous frame,
 * when the caller draws less often than the display refreshes (an idle sky); it defaults to the
 * time since the last frame drawn. Returns true while something a hand or the app is driving is
 * still in motion; false when only the ambient drift is left, so the caller may draw less often.
 */
export function runFrame(scene: Scene, ctx: Ctx, now: number, sinks: Sinks, gapMs?: number): boolean {
  const { signals } = scene;
  const frameMs = scene.last < 0 ? 0 : now - scene.last;
  const gap = gapMs ?? frameMs;
  const dt = clamp(frameMs / 1000, 0, MAX_DT);
  scene.last = now;
  scene.time += dt;
  const time = scene.time;

  // The slow-device step-down counts real frame gaps (MOTION.md §11).
  if (gap > 0 && time >= scene.qualityFrom && stepQuality(scene.quality, gap)) signals.follow = followsPointer(scene.quality.level);
  const still = scene.still || standsStill(scene.quality.level);

  let busy = false;
  if (still) settleSignals(signals, false);
  else busy = stepSignals(signals, dt);
  const scroll = signals.scroll.x;
  const fade = skyFade(time - scene.fadeFrom, still);

  // Nebula at work: a target that has gone is no target; `done` returns to idle by itself; a held
  // result lets go once another box is chosen.
  scene.work = lostWork(scene.work, scene.work.target !== null && !scene.work.target.has, time);
  scene.work = settleWork(scene.work, time);
  const chosen = still ? { entry: null, target: null } : choose(scene);
  if (scene.work.held && chosen.target !== scene.work.target) scene.work = releaseWork(scene.work, time);
  if (chosen.entry !== scene.active) {
    if (scene.active) {
      scene.previous = scene.active;
      scene.previousLeft = time;
      scene.previousProgress = drawProgress(time - scene.activeSince);
    }
    scene.active = chosen.entry;
    scene.activeSince = time;
    sinks.active(chosen.entry?.id ?? null);
  }
  // Tightening and the travelling point belong to the working target, never to another box.
  const working = chosen.target !== null && chosen.target === scene.work.target;
  const tight = working ? workTight(scene.work, time) : 0;
  scene.orbit += dt * DUST.orbit * (working ? workOrbit(scene.work, time) : 1);

  // The arrival at Nebula: the galaxy's progress, and the field's turn about the bar.
  const arrival = stepArrival(scene, time, dt, still);

  // DOM layers: photos take a pose, reveals on the motion-value path take a progress.
  for (let i = 0; i < scene.photos.length; i++) {
    const layer = scene.photos[i]!;
    photoPose(layer.act, layer.frame, { scroll, leanX: signals.leanX.x, leanY: signals.leanY.x, viewH: signals.viewH, time }, still, i, layer.pose);
    sinks.photo(i, layer.pose);
  }
  for (let i = 0; i < scene.reveals.length; i++) {
    const r = scene.reveals[i]!;
    const p = still || !r.record.has ? 1 : revealProgress(r.record.box.y, r.reach, scroll, signals.viewH);
    if (p !== r.last) {
      r.last = p;
      sinks.reveal(r.id, p);
    }
  }

  // The canvas. Device pixels, identity transform, back to front.
  const dpr = scene.dpr;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, Math.ceil(scene.viewW * dpr), Math.ceil(scene.viewH * dpr));
  pose.viewW = scene.viewW;
  pose.viewH = scene.viewH;
  pose.dpr = dpr;
  pose.scroll = still ? 0 : scroll + scene.fieldScroll;
  pose.leanX = signals.leanX.x;
  pose.leanY = signals.leanY.x;
  pose.travel = still ? scene.travel.to : tweenAt(scene.travel, CURVE.standard, time);
  pose.progress = still ? 0 : dollyProgress(scene, time);
  pose.time = time;
  pose.twinkle = !still;
  pose.fade = fade;
  pose.spin = scene.arrival && arrival.box ? spin : null;
  scene.drawn = drawStars(ctx, scene.field, scene.stars, pose, scene.palette, scene.starTints);
  // A little more density inside each photo that is showing. Not in a still sky: there the photos
  // sit in the page and scroll with it, and a frame that does not move cannot follow them.
  if (!still) {
    for (let i = 0; i < scene.photos.length; i++) {
      const { act, frame, pose: at } = scene.photos[i]!;
      if (at.opacity <= 0 || act.strength <= 0) continue;
      const centreY = act.side === "top" ? 0.34 : act.side === "bottom" ? 0.66 : 0.5;
      scene.drawn += drawCluster(ctx, scene.cluster, i, frame.left + at.x, at.y, frame.width, frame.height, centreY, (at.opacity / act.strength) * fade, scene.viewW, scene.viewH, dpr, scene.palette);
    }
  }

  const dustN = Math.floor(Math.min(scene.dust.n, Math.round((scene.viewW * scene.viewH) / DUST.area)) * dustShare(scene.quality.level));
  if (!still) {
    stepShootingStars(scene.shooting, time, scene.viewW, scene.viewH);
    if (scene.shooting.live) drawShootingStar(ctx, scene.shooting.live, time, dpr, fade, scene.palette);

    // Constellations move with the content, so their boxes use the scroll position as reported.
    if (scene.previous) {
      const left = 1 - clamp((time - scene.previousLeft) / CONSTELLATION.fadeOut, 0, 1);
      if (left <= 0 || !scene.previous.record.has) scene.previous = null;
      else drawConstellation(ctx, constellationPoints(toViewBox(scene.previous.record.box, signals.scrollY, view), scene.previous.id, points), scene.previousProgress, left, dpr, scene.palette);
    }
    if (scene.active?.record.has) {
      const since = time - scene.activeSince;
      drawConstellation(ctx, constellationPoints(toViewBox(scene.active.record.box, signals.scrollY, view), scene.active.id, points), drawProgress(since), clamp(since / CONSTELLATION.fadeIn, 0, 1) * fade, dpr, scene.palette);
    }
    const target = chosen.target?.has ? toViewBox(chosen.target.box, signals.scrollY, view) : null;
    const streaming = working ? streamingFor(scene.work, time) : -1;
    if (target && streaming >= 0) drawLapPoint(ctx, target, streaming, fade, dpr, scene.palette);

    if (arrival.progress >= 0 && arrival.box && scene.arrival) swirlDust(scene.dust, dustN, scene.arrival.fromX, scene.arrival.fromY, arrival.box, arrival.progress);
    else stepDust(scene.dust, dustN, {
      viewW: scene.viewW,
      viewH: scene.viewH,
      dt,
      time,
      scrolled: signals.scrollY - scene.dustScrollY,
      pointerX: signals.pointerX,
      pointerY: signals.pointerY,
      pointerOn: signals.pointerOn && signals.follow,
      target,
      tight,
      orbit: scene.orbit,
    });
  }
  scene.dustScrollY = signals.scrollY;
  drawDust(ctx, scene.dust, dustN, dpr, still ? 0 : signals.velocity, fade, scene.palette, scene.dustTints);

  if (still) return false;
  drawRail(ctx, scene.railCentres.length, railPosition(scene.railCentres, scroll + signals.viewH / 2), scene.viewW, scene.viewH, dpr, fade, scene.palette);
  // Still in motion: a hand (scroll, pointer), a route change, a constellation drawing or
  // fading, Nebula at work, a shooting star. Otherwise only the ambient is left: twinkle, drift,
  // breath and the slow fade-in.
  return (
    busy ||
    time < scene.travel.at + scene.travel.dur ||
    time < scene.dollyAt + DURATION.slow / 1000 ||
    scene.previous !== null ||
    (scene.active !== null && time - scene.activeSince < CONSTELLATION.delay + CONSTELLATION.draw) ||
    workLeads(scene.work) ||
    scene.shooting.live !== null ||
    scene.arrival !== null
  );
}
