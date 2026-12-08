"use client";

// The sky's inputs (docs/design/MOTION.md §3): scroll, scroll velocity and the pointer, each a
// motion value. Listeners write the raw values when the browser reports them; the sky's loop
// smooths them once a frame (stepSignals) and nothing here sets React state.

import { motionValue, type MotionValue } from "motion/react";
import { useEffect, useState } from "react";
import { clamp, lowPass, settleSpring, stepSpring, type SpringState } from "@/lib/motion/spring";
import { SPRING } from "@/lib/motion/tokens";

/** Scroll velocity is clamped to this, in px per second (MOTION.md §3). */
export const MAX_VELOCITY = 1200;
/** The low-pass on scroll velocity: about seven frames at 60 Hz. */
const VELOCITY_TAU = 0.12;

/** A stretch of the page with its own keyframes: progress runs 0 to 1 from `start` to `end`. */
export interface ActRange {
  id: string;
  /** scrollY (px) where the act's progress is 0 */
  start: number;
  /** scrollY (px) where the act's progress is 1 */
  end: number;
}

/**
 * What the loop reads and writes each frame: plain numbers, no allocation. Listeners own the raw
 * half; stepSignals owns the smoothed half.
 */
export interface SignalStore {
  // Raw, written by listeners.
  scrollY: number;
  viewW: number;
  viewH: number;
  /** The document's scrollable height. */
  pageH: number;
  /** Pointer in client px. Meaningful only while pointerOn. */
  pointerX: number;
  pointerY: number;
  /** A mouse or pen is in the window. Touch never sets it (MOTION.md §6: no pointer, no lean). */
  pointerOn: boolean;
  /** False once a slow device has stepped down (MOTION.md §11), and under reduced motion. */
  follow: boolean;
  /** A listener saw scroll or the pointer move since the loop last looked: an idle loop wakes on it. */
  input: boolean;
  acts: ActRange[];
  // Smoothed, written by stepSignals.
  scroll: SpringState;
  leanX: SpringState;
  leanY: SpringState;
  velocity: number;
  /** scrollY at the previous step, for velocity. */
  prevScrollY: number;
}

export function createSignalStore(): SignalStore {
  return {
    scrollY: 0,
    viewW: 0,
    viewH: 0,
    pageH: 0,
    pointerX: 0,
    pointerY: 0,
    pointerOn: false,
    follow: true,
    input: false,
    acts: [],
    scroll: { x: 0, v: 0 },
    leanX: { x: 0, v: 0 },
    leanY: { x: 0, v: 0 },
    velocity: 0,
    prevScrollY: 0,
  };
}

/** The pointer as a fraction of the window, -0.5 to 0.5 on each axis; 0 with no pointer. Pure. */
export function pointerFraction(store: Pick<SignalStore, "pointerX" | "pointerY" | "pointerOn" | "follow" | "viewW" | "viewH">): [number, number] {
  if (!store.pointerOn || !store.follow || store.viewW <= 0 || store.viewH <= 0) return [0, 0];
  return [clamp(store.pointerX / store.viewW - 0.5, -0.5, 0.5), clamp(store.pointerY / store.viewH - 0.5, -0.5, 0.5)];
}

/** How far down the page a scroll position is, 0 to 1. A page that cannot scroll is at 0. Pure. */
export function pageProgress(scroll: number, pageH: number, viewH: number): number {
  const max = pageH - viewH;
  return max > 1 ? clamp(scroll / max, 0, 1) : 0;
}

/** An act's progress at a scroll position, 0 to 1. Pure. */
export function actProgress(act: ActRange, scroll: number): number {
  const span = act.end - act.start;
  return span > 0 ? clamp((scroll - act.start) / span, 0, 1) : scroll >= act.end ? 1 : 0;
}

/**
 * One frame of smoothing: scroll through the `scroll` spring, the pointer through `follow`, velocity
 * through a low-pass and a clamp. Returns true while anything is still moving, so an idle sky can
 * tell. Pure apart from mutating `store`.
 */
export function stepSignals(store: SignalStore, dt: number): boolean {
  const [px, py] = pointerFraction(store);
  let moving = stepSpring(store.scroll, store.scrollY, SPRING.scroll, dt, 0.01);
  moving = stepSpring(store.leanX, px, SPRING.follow, dt, 0.0002) || moving;
  moving = stepSpring(store.leanY, py, SPRING.follow, dt, 0.0002) || moving;
  if (dt > 0) {
    const raw = clamp((store.scrollY - store.prevScrollY) / dt, -MAX_VELOCITY, MAX_VELOCITY);
    store.velocity = clamp(lowPass(store.velocity, raw, dt, VELOCITY_TAU), -MAX_VELOCITY, MAX_VELOCITY);
    if (Math.abs(store.velocity) < 0.5) store.velocity = 0;
    else moving = true;
  }
  store.prevScrollY = store.scrollY;
  return moving;
}

/** Put every smoothed value on its target with no motion: the first frame, a route change, reduced motion. */
export function settleSignals(store: SignalStore, lean = true): void {
  const [px, py] = lean ? pointerFraction(store) : [0, 0];
  settleSpring(store.scroll, store.scrollY);
  settleSpring(store.leanX, px);
  settleSpring(store.leanY, py);
  store.velocity = 0;
  store.prevScrollY = store.scrollY;
}

/** The signals as motion values, for DOM layers and for components that follow the sky. */
export interface SkySignals {
  /** Scroll position in px, as the browser reports it. */
  scrollY: MotionValue<number>;
  /** Scroll position through the `scroll` spring. */
  scroll: MotionValue<number>;
  /** How far down the page, 0 to 1, smoothed. */
  progress: MotionValue<number>;
  /** Scroll velocity in px per second: low-passed, clamped to ±1200. */
  velocity: MotionValue<number>;
  /** The pointer as a fraction of the window, -0.5 to 0.5, as reported. 0 with no pointer. */
  pointerX: MotionValue<number>;
  pointerY: MotionValue<number>;
  /** The pointer through the `follow` spring: what the sky leans by. */
  leanX: MotionValue<number>;
  leanY: MotionValue<number>;
  /** One act's progress, 0 to 1, smoothed. The same motion value for the same id. */
  act(id: string): MotionValue<number>;
  /** The numbers behind the motion values; the loop's copy. */
  readonly store: SignalStore;
}

/** Copy the store's current values into the motion values. Motion skips a value that did not change. */
export function publishSignals(signals: SkySignals, acts: Map<string, MotionValue<number>>): void {
  const { store } = signals;
  const [px, py] = pointerFraction(store);
  signals.scrollY.set(store.scrollY);
  signals.scroll.set(store.scroll.x);
  signals.progress.set(pageProgress(store.scroll.x, store.pageH, store.viewH));
  signals.velocity.set(store.velocity);
  signals.pointerX.set(px);
  signals.pointerY.set(py);
  signals.leanX.set(store.leanX.x);
  signals.leanY.set(store.leanY.x);
  for (const act of store.acts) acts.get(act.id)?.set(actProgress(act, store.scroll.x));
}

/** The signals plus what a loop needs from them. */
export interface SkySignalsApi extends SkySignals {
  /** Smooth by one frame of `dt` seconds and publish. Returns true while anything is still moving. */
  step(dt: number): boolean;
  /** Put every smoothed value on its target at once and publish. */
  settle(lean?: boolean): void;
  /** Copy the store into the motion values (for a loop that steps the store itself). */
  publish(): void;
  /** Start listening to the window: scroll, pointer, size. Returns the way to stop. Browser only. */
  listen(): () => void;
}

/** Listen to the window and write what it reports into the store. Event time: never in a frame. */
function listen(store: SignalStore, publish: () => void): () => void {
  const size = () => {
    store.viewW = document.documentElement.clientWidth;
    store.viewH = window.innerHeight;
    store.pageH = document.documentElement.scrollHeight;
  };
  const onScroll = () => {
    store.scrollY = window.scrollY;
    store.input = true;
  };
  const onMove = (e: PointerEvent) => {
    if (e.pointerType === "touch") return;
    store.pointerX = e.clientX;
    store.pointerY = e.clientY;
    store.pointerOn = true;
    store.input = true;
  };
  const onLeave = () => {
    store.pointerOn = false;
    store.input = true;
  };
  // A touch after a mouse: the pointer is gone, so the lean returns to 0.
  const onDown = (e: PointerEvent) => {
    if (e.pointerType === "touch") store.pointerOn = false;
  };
  size();
  onScroll();
  settleSignals(store);
  publish();
  // The page's height changes without a window resize when content loads.
  const page = new ResizeObserver(size);
  page.observe(document.body);
  window.addEventListener("resize", size, { passive: true });
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("pointermove", onMove, { passive: true });
  window.addEventListener("pointerdown", onDown, { passive: true });
  document.documentElement.addEventListener("pointerleave", onLeave);
  window.addEventListener("blur", onLeave);
  return () => {
    page.disconnect();
    window.removeEventListener("resize", size);
    window.removeEventListener("scroll", onScroll);
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerdown", onDown);
    document.documentElement.removeEventListener("pointerleave", onLeave);
    window.removeEventListener("blur", onLeave);
  };
}

/** Build the signals: motion values, their store, and the calls that move one into the other. */
export function createSkySignals(): SkySignalsApi {
  const acts = new Map<string, MotionValue<number>>();
  const store = createSignalStore();
  const signals: SkySignals = {
    scrollY: motionValue(0),
    scroll: motionValue(0),
    progress: motionValue(0),
    velocity: motionValue(0),
    pointerX: motionValue(0),
    pointerY: motionValue(0),
    leanX: motionValue(0),
    leanY: motionValue(0),
    act(id) {
      let mv = acts.get(id);
      if (!mv) {
        mv = motionValue(0);
        acts.set(id, mv);
      }
      return mv;
    },
    store,
  };
  const publish = () => publishSignals(signals, acts);
  return {
    ...signals,
    step(dt) {
      const moving = stepSignals(store, dt);
      publish();
      return moving;
    },
    settle(lean = true) {
      settleSignals(store, lean);
      publish();
    },
    publish,
    listen: () => listen(store, publish),
  };
}

/**
 * The sky's signals: scroll position, per-act progress, smoothed velocity and the pointer in
 * window fractions, all as motion values. Listeners write the raw values when the browser reports
 * them; the caller's loop smooths and publishes them once a frame (`step`, or `publish` after
 * stepping the store itself). No React state changes after mount.
 */
export function useSkySignals(): SkySignalsApi {
  const [signals] = useState(createSkySignals);
  useEffect(() => signals.listen(), [signals]);
  return signals;
}
