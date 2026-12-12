// The sky's engine: the one loop, the focus registry, the acts and their photo layers, reveals and
// the working state (docs/design/MOTION.md §3, §9, §10). Browser only, and not React: the provider
// creates one, starts it in an effect and hands it to the hooks.
//
// Two kinds of code live here and never mix:
// - Event time: observers, listeners and calls from React measure boxes, resize the canvas and
//   rebuild lists. This is the only place layout is read.
// - Frame time: `tick` calls runFrame with what event time cached, and writes motion values.

import { cancelFrame, frame, motionValue, type MotionValue } from "motion/react";
import { type BoxWatcher, createBoxWatcher, type Watched } from "@/lib/motion/boxes";
import { revealPlan, type RevealPlan, revealStyle } from "@/lib/motion/reveal";
import { type ActRange, settleSignals, type SkySignalsApi } from "@/lib/motion/signals";
import { DURATION } from "@/lib/motion/tokens";
import type { SkyImage } from "@/lib/sky";
import { type Act, type ActKind, actRange, PHOTO, type PhotoFrame, photoFrame, type PhotoPose, photoRate, type PhotoSide } from "@/components/sky/acts";
import { DUST, placeDust } from "@/components/sky/draw/dust";
import { type Depth, DEPTHS, leanOffset, placeStar } from "@/components/sky/draw/field";
import type { Palette } from "@/components/sky/draw/stars";
import { createArrival, createScene, dollyProgress, type FocusEntry, lastPose, type PhotoLayer, type RevealEntry, type Scene, type Sinks, sizeScene } from "@/components/sky/frame";
import { canvasRatio, createStats, type FrameStats, isSoftwareRenderer, recordFrame } from "@/components/sky/quality";
import { createCanvasRenderer, type SkyRenderer } from "@/components/sky/renderer";
import { IDLE_WORK, nextWork, type SkyWork } from "@/components/sky/work";

/** What a page declares for one act (see useSkyActs). */
export interface ActSpec {
  id: string;
  /** The stretch of page the act covers. */
  el: Element | null;
  /** `header` for a band on screen at the top of the page; `section` (the default) further down. */
  kind?: ActKind;
  photo?: SkyImage | null;
  side?: PhotoSide;
  strength?: number;
  mirror?: boolean;
  turn?: 1 | -1;
}

/** A photo layer as React renders it: stable motion values, and the box its element takes. */
export interface PhotoView {
  key: string;
  photo: SkyImage;
  side: PhotoSide;
  mirror: boolean;
  frame: PhotoFrame;
  x: MotionValue<number>;
  y: MotionValue<number>;
  scale: MotionValue<number>;
  rotate: MotionValue<number>;
  opacity: MotionValue<number>;
}

/** The header band every page header draws (components/ui/Backdrop): the default act. */
const HEADER_SELECTOR = '[data-shade="header"]';
/** A page's header band starts at the top of the page, under the banner at most. A band of the
 * same kind further down (a sample on the kitchen sink) is not the page's header. */
const HEADER_MAX_TOP = 160;
/** The mark the sky puts on the page's header band, so sky.css lets the sky through it. */
const HEADER_MARK = "data-sky-header";
/** The veil under a page's body starts this far above the foot of its header band, px: its ramp
 * (sky.css) is over by the foot, in the band's own bottom padding. */
const VEIL_RAMP = 40;

/** Px the star field eases on a route change (MOTION.md §8). */
export const TRAVEL = 24;

/** Seconds after the sky starts, and after a route change, before slow frames count toward the
 * step-down (MOTION.md §11): hydration and a new page's first render are not a slow device. */
const LOAD_GRACE = 4;
const ROUTE_GRACE = 2;

/** With only the ambient left (twinkle, drift, breath, the fade-in), the sky draws this often, in
 * ms: about 20 frames a second. Anything a hand or the app drives is drawn on every frame. */
export const IDLE_INTERVAL = 45;
/** The loop's first frame waits for the page to be idle after load, this long at most, in ms:
 * hydration and the first data come first (MOTION.md §1 rule 4: content never waits for motion). */
const START_WAIT = 2000;

/** Whether this browser draws in software, asked once through a throwaway WebGL context. Event time. */
function drawsInSoftware(): boolean {
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    if (!gl) return false;
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    const name = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return isSoftwareRenderer(name);
  } catch {
    return false;
  }
}

/** Run `fn` when the main thread is idle, or after `timeout` ms at the latest. Returns a canceller. */
function whenIdle(fn: () => void, timeout: number): () => void {
  if (typeof requestIdleCallback === "function") {
    const id = requestIdleCallback(fn, { timeout });
    return () => cancelIdleCallback(id);
  }
  // Safari before 26 has no requestIdleCallback: a short wait after load does.
  const id = window.setTimeout(fn, 300);
  return () => window.clearTimeout(id);
}

/** What tests and the perf budget read through `window.__glintSky`. */
export interface SkyDebug {
  /** Frames drawn, and the sky's own work per frame in ms: average, worst, last. */
  stats(): { frames: number; avgMs: number; maxMs: number; lastMs: number };
  resetStats(): void;
  /** How far each depth is shifted toward the cursor right now, px: [x, y] for far, mid, near. */
  lean(): { far: [number, number]; mid: [number, number]; near: [number, number] };
  /**
   * One bright star of each depth that the last frame drew: its index, and the device pixel of the
   * canvas it was put at. `star(index)` says where the same star is now (null when off screen).
   */
  sample(): { index: number; depth: number; x: number; y: number }[];
  star(index: number): { x: number; y: number } | null;
  state(): { mode: "live" | "still" | "paused"; work: SkyWork; active: number | null; stars: number; drawn: number; dust: number; quality: number; canvas: [number, number]; ratio: number; photos: number; travel: number };
  /** The arrival at Nebula: its phase ("wait" for the bar's box), the field's turn in degrees and its dolly. */
  arrival(): { phase: "wait" | "swirl" | "settle" | null; turnDeg: number; zoom: number; since: number; count: number };
  /** Every dust point drawn, in window px: [x0, y0, x1, y1, …]. Tests only. */
  dust(): number[];
}

declare global {
  interface Window {
    __glintSky?: SkyDebug;
    /** Tests of the moving sky set this before the page loads: the sky moves even where it would
     * otherwise stand still (a software-rendered headless browser) or step down (a loaded CI machine). */
    __glintSkyHold?: boolean;
  }
}

interface ActEntry {
  spec: ActSpec;
  act: Act;
  record: Watched | null;
  stop: (() => void) | null;
  view: PhotoView | null;
}

interface RevealItem {
  el: HTMLElement;
  record: Watched | null;
  stop: (() => void) | null;
  progress: MotionValue<number>;
  entry: RevealEntry;
  plan: RevealPlan | null;
}

interface FocusItem {
  el: Element;
  entry: FocusEntry | null;
  stop: (() => void) | null;
  rail: boolean;
  active: MotionValue<number>;
  focused: boolean;
  id: number;
  onIn: () => void;
  onOut: (e: Event) => void;
}

const EMPTY: readonly PhotoView[] = Object.freeze([]);
const NO_RECORD: Watched = { el: null as unknown as Element, box: { x: 0, y: 0, w: 0, h: 0 }, has: false, seen: false };

/** True where a view() timeline can drive <Reveal> off the main thread; elsewhere a motion value does. */
export const supportsViewTimeline = (): boolean => typeof CSS !== "undefined" && CSS.supports("animation-timeline: view()");

export class SkyEngine {
  private readonly scene: Scene;
  private readonly stats: FrameStats = createStats();
  private boxes: BoxWatcher | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private renderer: SkyRenderer | null = null;
  private running = false;
  private started = false;
  private visible = true;
  private onScreen = true;
  private nextId = 1;
  private readonly focusItems: FocusItem[] = [];
  private readonly revealItems: RevealItem[] = [];
  private declared: ActEntry[] | null = null;
  private fallback: ActEntry[] = [];
  private photoViews: readonly PhotoView[] = EMPTY;
  private readonly listeners = new Set<() => void>();
  private header: Element | null = null;
  /** The sky's own element (.sky): the veil's start and whether the body is open are written on it. */
  private root: HTMLElement | null = null;
  /** How many callers have opened this page's body to the sky (useSkyOpen). Declared acts open it too. */
  private opened = 0;
  /** The last setWork call, replayed when the engine starts (and after a strict-mode remount). */
  private wanted: { state: SkyWork; el: Element | null | undefined } | null = null;
  private workStop: (() => void) | null = null;
  /** The arrival's bar, watched while the galaxy lasts. */
  private arrivalStop: (() => void) | null = null;
  /** Arrivals started since the page loaded (the debug handle reports it). */
  private arrivalCount = 0;
  private workEl: Element | null = null;
  private cleanups: (() => void)[] = [];
  /** Whether the last frame had anything in motion beyond the ambient; an idle sky draws less often. */
  private busy = true;
  private lastTick = -1;
  /** Timestamp of the last frame drawn. */
  private lastDraw = -1;
  /** The page has been idle once since load: the loop may run. */
  private settled = false;
  /** Reduced motion is asked for (the system setting or the Settings toggle). */
  private reduced = false;
  /** This device cannot move the sky: it draws in software, or it stepped all the way down. */
  private slow = false;
  /** The sky has drawn at least one frame: the page's header band may hand over to it. */
  private drawn = false;
  /** performance.now() until which the scroll spring snaps: a route change is not travel. */
  private snapUntil = 0;
  private readonly cssReveal: boolean;
  private readonly sinks: Sinks;

  constructor(private readonly signals: SkySignalsApi) {
    this.scene = createScene(signals.store, LOAD_GRACE);
    this.cssReveal = typeof window !== "undefined" && supportsViewTimeline();
    this.sinks = {
      photo: (index, pose) => this.writePhoto(index, pose),
      reveal: (id, progress) => {
        const item = this.revealItems.find((r) => r.entry.id === id);
        if (!item) return;
        item.progress.set(progress);
        const style = revealStyle(progress);
        item.el.style.opacity = String(style.opacity);
        item.el.style.translate = `0 ${style.y}px`;
      },
      active: (id) => {
        for (const item of this.focusItems) item.active.set(item.id === id ? 1 : 0);
      },
    };
  }

  // ---------------------------------------------------------------- lifecycle (event time)

  /** Attach observers and start the loop. Safe to call again after stop(). */
  start(): void {
    if (this.started || typeof window === "undefined") return;
    this.started = true;
    const boxes = createBoxWatcher();
    this.boxes = boxes;
    for (const item of this.focusItems) this.watchFocus(item);
    for (const item of this.revealItems) this.watchReveal(item);
    for (const entry of this.declared ?? []) this.watchAct(entry);
    if (this.wanted && this.wanted.state !== "idle") this.setWork(this.wanted.state, this.wanted.el);
    this.cleanups.push(boxes.subscribe(() => this.onBoxes()));

    const onVisibility = () => {
      this.visible = document.visibilityState === "visible";
      this.sync();
    };
    document.addEventListener("visibilitychange", onVisibility);
    this.cleanups.push(() => document.removeEventListener("visibilitychange", onVisibility));
    this.visible = document.visibilityState === "visible";

    // A theme change repaints the sky in the new theme's tokens.
    const theme = new MutationObserver(() => {
      this.readPalette();
      this.redrawIfStill();
    });
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    this.cleanups.push(() => theme.disconnect());

    document.documentElement.dataset.sky = this.scene.still ? "still" : "live";
    if (window.__glintSkyHold) this.scene.qualityFrom = Number.POSITIVE_INFINITY;
    this.readPalette();
    this.refreshActs();
    this.exposeDebug();
    // The loop waits for the page to be idle; a still sky is one cheap frame and need not wait.
    this.cleanups.push(
      whenIdle(() => {
        this.settled = true;
        // No GPU acceleration: the sky starts where a slow device ends up (MOTION.md §11), still.
        if (!window.__glintSkyHold && !this.scene.still && drawsInSoftware()) {
          this.slow = true;
          this.applyStill();
        }
        this.sync();
      }, START_WAIT),
    );
    this.sync();
  }

  stop(): void {
    if (!this.started) return;
    this.started = false;
    this.settled = false;
    this.drawn = false;
    this.pause();
    for (const off of this.cleanups) off();
    this.cleanups = [];
    for (const item of this.focusItems) {
      item.stop?.();
      item.stop = null;
      item.entry = null;
    }
    for (const item of this.revealItems) {
      item.stop?.();
      item.stop = null;
      item.record = null;
      item.plan = null; // decided again on the next start
    }
    for (const entry of [...(this.declared ?? []), ...this.fallback]) {
      entry.stop?.();
      entry.stop = null;
      entry.record = null;
    }
    this.fallback = [];
    this.markHeader(null);
    this.workStop?.();
    this.workStop = null;
    this.workEl = null;
    this.arrivalStop?.();
    this.arrivalStop = null;
    this.scene.arrival = null;
    this.scene.work = IDLE_WORK;
    this.scene.focus = [];
    this.scene.reveals = [];
    this.scene.active = null;
    this.scene.previous = null;
    this.boxes?.destroy();
    this.boxes = null;
    if (window.__glintSky === this.debug) delete window.__glintSky;
  }

  /** The canvas mounted or unmounted. `wrap` is the element whose size the canvas takes. */
  setCanvas(canvas: HTMLCanvasElement | null, wrap: HTMLElement | null): () => void {
    this.canvas = canvas;
    this.renderer = canvas ? createCanvasRenderer(canvas) : null;
    this.root = wrap?.parentElement ?? null;
    if (!canvas || !wrap) return () => {};
    this.refreshActs();
    const size = new ResizeObserver((entries) => {
      const rect = entries[entries.length - 1]?.contentRect;
      if (rect) this.resize(rect.width, rect.height);
    });
    size.observe(wrap);
    // Off screen (a print layout, a hidden ancestor): the loop has nothing to show.
    const seen = new IntersectionObserver((entries) => {
      this.onScreen = entries[entries.length - 1]?.isIntersecting ?? true;
      this.sync();
    });
    seen.observe(wrap);
    return () => {
      size.disconnect();
      seen.disconnect();
      if (this.canvas === canvas) {
        this.canvas = null;
        this.renderer = null;
        this.sync();
      }
    };
  }

  /** Reduced motion on or off: one settled frame, or the loop. */
  setStill(reduced: boolean): void {
    this.reduced = reduced;
    this.applyStill();
  }

  /** The sky stands still when reduced motion is asked for, or when this device cannot move it. */
  private applyStill(): void {
    const still = this.reduced || this.slow;
    if (this.scene.still === still) return;
    this.scene.still = still;
    if (still) {
      // The settled frame is always the same one: dust where the seed put it, no travel, no work.
      placeDust(this.scene.dust, this.scene.viewW, this.scene.viewH);
      this.scene.travel = { from: 0, to: 0, at: 0, dur: 0 };
      this.scene.fieldScroll = 0;
      this.scene.dollyAt = Number.NEGATIVE_INFINITY;
      this.scene.active = null;
      this.scene.previous = null;
      for (const item of this.focusItems) item.active.set(0);
    }
    // Leaving a still sky: it is already on screen, so it does not fade in again from nothing.
    if (!still) this.scene.fadeFrom = Number.NEGATIVE_INFINITY;
    this.signals.store.follow = !still && this.scene.quality.level < 2;
    if (this.started) document.documentElement.dataset.sky = still ? "still" : "live";
    this.layoutPhotos();
    this.applyReveals();
    this.emit();
    this.sync();
  }

  /** A route change: the field eases 24 px in the direction of travel, and scroll snaps to the new page. */
  navigate(direction: 1 | -1): void {
    const { scene } = this;
    const { store } = this.signals;
    // Where the field was on the page being left: its scroll and its dolly.
    const leftScroll = store.scroll.x;
    const leftDolly = dollyProgress(scene, scene.time);
    this.snapUntil = performance.now() + DURATION.slow;
    store.scrollY = window.scrollY;
    settleSignals(store, !scene.still);
    this.signals.publish();
    if (scene.still) return this.refreshActs();
    // The sky is one continuous space: the new page starts at its own scroll position, and the
    // field carries the difference, so no star jumps. The dolly eases to the new page's; the dust
    // does not take the change of scroll for a drag.
    scene.fieldScroll += leftScroll - store.scrollY;
    scene.dollyFrom = leftDolly;
    scene.dollyAt = scene.time;
    scene.dustScrollY = store.scrollY;
    scene.qualityFrom = Math.max(scene.qualityFrom, scene.time + ROUTE_GRACE);
    scene.quality.slow = 0;
    const from = scene.travel.to;
    scene.travel = { from, to: from + direction * TRAVEL, at: scene.time, dur: DURATION.slow / 1000 };
    this.boxes?.measureAll();
    this.refreshActs();
  }

  private sync(): void {
    const should = this.started && this.settled && this.visible && this.onScreen && !this.scene.still && this.renderer !== null;
    if (should && !this.running) {
      this.running = true;
      this.scene.last = -1;
      this.lastTick = -1;
      this.lastDraw = -1;
      this.busy = true;
      frame.update(this.tick, true);
    } else if (!should && this.running) {
      this.pause();
    }
    if (this.started && this.scene.still) this.redrawIfStill();
  }

  private pause(): void {
    if (!this.running) return;
    this.running = false;
    cancelFrame(this.tick);
  }

  private resize(width: number, height: number): void {
    const { scene, renderer } = this;
    if (!renderer || width <= 0 || height <= 0) return;
    const dpr = canvasRatio(width, height, window.devicePixelRatio);
    renderer.resize(width, height, dpr);
    sizeScene(scene, width, height, dpr);
    this.layoutPhotos();
    this.sync();
    // Sizing a canvas clears it. Draw again now, in the observer's callback (after this frame's
    // tick, before paint), so a window being resized never shows a blank sky.
    if (this.running) {
      this.lastDraw = performance.now();
      this.busy = renderer.frame(scene, this.lastDraw, this.sinks, 0);
      this.signals.publish();
    }
  }

  private readPalette(): void {
    const css = getComputedStyle(document.documentElement);
    const token = (name: string) => css.getPropertyValue(name).trim();
    const ink = token("--ink");
    const soft = token("--brand-soft");
    const brand = token("--brand");
    const lit = token("--hand");
    if (!ink) return;
    this.scene.palette = { stars: [ink, ink, soft || ink, lit || ink], dust: [soft || ink, brand || ink, lit || ink, ink], line: soft || ink, lit: lit || ink } satisfies Palette;
  }

  /** Under reduced motion the canvas holds one settled frame; redraw it when what it shows changed. */
  private redrawIfStill(): void {
    if (!this.started || !this.scene.still || !this.renderer || this.scene.viewW <= 0) return;
    this.scene.last = -1;
    this.renderer.frame(this.scene, performance.now(), this.sinks);
    if (!this.drawn) this.firstFrame();
  }

  // ---------------------------------------------------------------- the frame

  private readonly tick = (data: { timestamp: number }): void => {
    const { renderer, scene } = this;
    if (!renderer || scene.viewW <= 0) return;
    // With only the ambient left, about 20 frames a second is enough: a third of the work while
    // idle. Scroll or the pointer wakes it on the very next frame.
    const gap = this.lastTick < 0 ? 0 : data.timestamp - this.lastTick;
    this.lastTick = data.timestamp;
    const { signals } = scene;
    if (!this.busy && !signals.input && this.lastDraw >= 0 && data.timestamp - this.lastDraw < IDLE_INTERVAL) return;
    signals.input = false;
    this.lastDraw = data.timestamp;
    const t0 = performance.now();
    if (t0 < this.snapUntil) {
      scene.signals.scroll.x = scene.signals.scrollY;
      scene.signals.scroll.v = 0;
    }
    const level = scene.quality.level;
    // The step-down counts the display's frame gaps, not the idle sky's doubled ones.
    this.busy = renderer.frame(scene, data.timestamp, this.sinks, gap);
    this.signals.publish();
    recordFrame(this.stats, performance.now() - t0);
    if (!this.drawn) this.firstFrame();
    // The galaxy is over: stop watching its bar.
    if (!scene.arrival && this.arrivalStop) {
      this.arrivalStop();
      this.arrivalStop = null;
    }
    // The last step of the slow-device step-down: the sky stands still from here on.
    if (level !== scene.quality.level && scene.quality.level >= 3) {
      queueMicrotask(() => {
        this.slow = true;
        this.applyStill();
      });
    }
  };

  /** After the first frame: the header band's still sky hands over to this one (see refreshActs). */
  private firstFrame(): void {
    this.drawn = true;
    queueMicrotask(() => this.refreshActs());
  }

  private writePhoto(index: number, pose: PhotoPose): void {
    const view = this.photoViews[index];
    if (!view) return;
    view.opacity.set(pose.opacity);
    // A layer nobody can see keeps its last transform: no style writes for it.
    if (pose.opacity === 0 && !this.scene.still) return;
    view.x.set(pose.x);
    view.y.set(pose.y);
    view.scale.set(pose.scale);
    view.rotate.set(pose.rotate);
  }

  // ---------------------------------------------------------------- boxes changed (event time)

  private onBoxes(): void {
    this.refreshActs();
    this.layoutPhotos();
    this.applyReveals();
    this.rebuildRail();
    this.redrawIfStill();
  }

  private rebuildRail(): void {
    const stops = this.scene.focus.filter((f) => f.rail && f.record.has).sort((a, b) => a.record.box.y - b.record.box.y);
    this.scene.railCentres = stops.map((f) => f.record.box.y + f.record.box.h / 2);
  }

  // ---------------------------------------------------------------- focus registry

  /** Register a box the sky may point at. `active` is 1 while it is the one, else 0. */
  registerFocus(el: Element, options: { rail?: boolean; active?: MotionValue<number> } = {}): { active: MotionValue<number>; stop: () => void } {
    const item: FocusItem = {
      el,
      entry: null,
      stop: null,
      rail: options.rail ?? true,
      active: options.active ?? motionValue(0),
      focused: false,
      id: this.nextId++,
      onIn: () => {
        item.focused = true;
        if (item.entry) item.entry.focused = true;
      },
      onOut: (e) => {
        const to = (e as FocusEvent).relatedTarget;
        if (to instanceof Node && el.contains(to)) return;
        item.focused = false;
        if (item.entry) item.entry.focused = false;
      },
    };
    this.focusItems.push(item);
    el.addEventListener("focusin", item.onIn);
    el.addEventListener("focusout", item.onOut);
    if (this.started) this.watchFocus(item);
    return {
      active: item.active,
      stop: () => {
        el.removeEventListener("focusin", item.onIn);
        el.removeEventListener("focusout", item.onOut);
        item.stop?.();
        const i = this.focusItems.indexOf(item);
        if (i >= 0) this.focusItems.splice(i, 1);
        this.scene.focus = this.scene.focus.filter((f) => f !== item.entry);
        if (this.scene.active === item.entry) this.scene.active = null;
        if (this.scene.previous === item.entry) this.scene.previous = null;
        item.active.set(0);
        this.rebuildRail();
      },
    };
  }

  private watchFocus(item: FocusItem): void {
    if (!this.boxes || item.stop) return;
    const { record, stop } = this.boxes.watch(item.el);
    item.stop = stop;
    const entry: FocusEntry = {
      id: item.id,
      record,
      box: record.box,
      get has() {
        return record.has;
      },
      focused: item.focused,
      rail: item.rail,
    };
    item.entry = entry;
    this.scene.focus.push(entry);
    this.rebuildRail();
  }

  // ---------------------------------------------------------------- reveals

  /**
   * Register a <Reveal>. The engine decides how it reveals (lib/motion/reveal) and marks the
   * element: `data-reveal="scrub"` with `--reveal-reach` for the CSS path, or opacity and
   * translate from a motion value where view() timelines are missing. Returns the way to stop.
   */
  registerReveal(el: HTMLElement): () => void {
    const item: RevealItem = { el, record: null, stop: null, progress: motionValue(1), entry: { record: NO_RECORD, reach: 0, last: 1, id: this.nextId++ }, plan: null };
    this.revealItems.push(item);
    if (this.started) this.watchReveal(item);
    return () => {
      item.stop?.();
      const i = this.revealItems.indexOf(item);
      if (i >= 0) this.revealItems.splice(i, 1);
      this.scene.reveals = this.scene.reveals.filter((r) => r !== item.entry);
      this.clearReveal(item);
    };
  }

  private watchReveal(item: RevealItem): void {
    if (!this.boxes || item.stop) return;
    const { record, stop } = this.boxes.watch(item.el);
    item.record = record;
    item.stop = stop;
    item.entry.record = record;
    this.applyReveal(item);
  }

  private clearReveal(item: RevealItem): void {
    delete item.el.dataset.reveal;
    item.el.style.removeProperty("--reveal-reach");
    item.el.style.removeProperty("opacity");
    item.el.style.removeProperty("translate");
    item.plan = null;
  }

  private applyReveals(): void {
    for (const item of this.revealItems) this.applyReveal(item);
  }

  private applyReveal(item: RevealItem): void {
    const { record } = item;
    if (!record?.has || !this.boxes) return;
    const { page } = this.boxes;
    const plan: RevealPlan = this.scene.still ? { mode: "rest", reach: 0 } : revealPlan(record.box.y, page.h, page.scrollH);
    if (item.plan && item.plan.mode === plan.mode && item.plan.reach === plan.reach) return;
    item.plan = plan;
    const onLoop = this.scene.reveals.includes(item.entry);
    if (plan.mode === "rest") {
      this.clearReveal(item);
      item.plan = plan;
      if (onLoop) this.scene.reveals = this.scene.reveals.filter((r) => r !== item.entry);
      return;
    }
    item.el.dataset.reveal = "scrub";
    item.el.style.setProperty("--reveal-reach", `${plan.reach}px`);
    if (this.cssReveal) return;
    // No view() timeline here (Firefox): the loop sets the progress, a motion value writes the style.
    item.entry.reach = plan.reach;
    item.entry.last = -1;
    if (!onLoop) this.scene.reveals.push(item.entry);
  }

  // ---------------------------------------------------------------- acts and photo layers

  /** A page declares its acts (useSkyActs). Returns the way to withdraw them. */
  declareActs(specs: readonly ActSpec[]): () => void {
    const entries = specs.map((spec, i) => this.makeAct(spec, i));
    this.releaseActs(this.declared);
    this.declared = entries;
    if (this.started) for (const entry of entries) this.watchAct(entry);
    this.refreshActs();
    return () => {
      if (this.declared !== entries) return;
      this.releaseActs(entries);
      this.declared = null;
      this.refreshActs();
    };
  }

  private makeAct(spec: ActSpec, index: number): ActEntry {
    const kind: ActKind = spec.kind ?? "section";
    const act: Act = {
      id: spec.id,
      kind,
      photo: spec.photo ?? null,
      side: spec.side ?? (kind === "header" ? "top" : index % 2 === 1 ? "right" : "left"),
      strength: spec.strength ?? PHOTO.strength,
      mirror: spec.mirror ?? false,
      turn: spec.turn ?? 1,
      rate: photoRate(index),
      box: { x: 0, y: 0, w: 0, h: 0 },
      has: false,
    };
    return { spec, act, record: null, stop: null, view: null };
  }

  private watchAct(entry: ActEntry): void {
    if (!this.boxes || entry.stop || !entry.spec.el) return;
    const { record, stop } = this.boxes.watch(entry.spec.el);
    entry.record = record;
    entry.stop = stop;
    entry.act.box = record.box;
  }

  private releaseActs(entries: ActEntry[] | null): void {
    for (const entry of entries ?? []) {
      entry.stop?.();
      entry.stop = null;
      entry.record = null;
    }
  }

  /**
   * Which acts apply: the page's own, or the default, "header then body": the Cliffs behind the
   * page header's band (components/ui/Backdrop marks it), stars below. The header is found by one
   * query when the page changes, never in a frame.
   */
  private refreshActs(): void {
    if (!this.started) return;
    if (!this.declared) {
      const el = document.querySelector(HEADER_SELECTOR);
      if (this.fallback[0]?.spec.el !== el) {
        this.releaseActs(this.fallback);
        this.fallback = el ? [this.makeAct({ id: "header", el, kind: "header", photo: "cliffs", side: "top" }, 0)] : [];
        for (const entry of this.fallback) this.watchAct(entry);
      }
    } else if (this.fallback.length) {
      this.releaseActs(this.fallback);
      this.fallback = [];
    }
    const entries = this.declared ?? this.fallback;
    const { store } = this.signals;
    const ranges: ActRange[] = [];
    let headerEnd = 0;
    let header: Element | null = null;
    for (const entry of entries) {
      entry.act.has = (entry.record?.has ?? false) && (this.declared !== null || entry.act.box.y < HEADER_MAX_TOP);
      if (!entry.act.has) continue;
      if (entry.act.kind === "header" && !header && entry.spec.el) header = entry.spec.el.matches(HEADER_SELECTOR) ? entry.spec.el : entry.spec.el.querySelector(HEADER_SELECTOR);
      const range = actRange(entry.act, store.viewH);
      ranges.push(range);
      if (entry.act.kind === "header") headerEnd = Math.max(headerEnd, range.end);
    }
    // The generic body act: from the end of the header to the end of the page.
    ranges.push({ id: "body", start: headerEnd, end: Math.max(headerEnd + 1, store.pageH - store.viewH) });
    store.acts = ranges;
    // Until the sky has drawn a frame the band keeps its own still sky, so the header is never bare.
    this.markHeader(this.drawn ? header : null);
    // The body's shade: from the foot of the header band down, unless the page has opened its body.
    if (this.root) {
      this.root.dataset.body = this.declared !== null || this.opened > 0 ? "open" : "veiled";
      this.root.style.setProperty("--sky-veil-top", `${Math.max(0, Math.round(headerEnd) - VEIL_RAMP)}px`);
    }
    this.layoutPhotos();
  }

  /**
   * Open this page's body to the sky: its figures all sit on a card or a well, so nothing real is
   * straight on the sky (DUNE.md §3). Until a page says so, its body is veiled. Returns the way to
   * close it again. A page that declares acts has opened its body by doing so.
   */
  openBody(): () => void {
    this.opened++;
    this.refreshActs();
    let closed = false;
    return () => {
      if (closed) return;
      closed = true;
      this.opened--;
      this.refreshActs();
    };
  }

  /** Mark the page's header band (and unmark the last one): its still sky steps aside for this one. */
  private markHeader(el: Element | null): void {
    if (this.header === el) return;
    this.header?.removeAttribute(HEADER_MARK);
    el?.setAttribute(HEADER_MARK, "");
    this.header = el;
  }

  /** Rebuild the photo layers when acts, their boxes, the window or the mode changed. */
  private layoutPhotos(): void {
    const entries = (this.declared ?? this.fallback).filter((e) => e.act.photo !== null && e.act.has);
    const { viewW, viewH } = this.scene;
    const layers: PhotoLayer[] = [];
    const views: PhotoView[] = [];
    let changed = entries.length !== this.photoViews.length;
    for (const entry of entries) {
      const next = photoFrame(entry.act, viewW || this.signals.store.viewW, viewH || this.signals.store.viewH);
      const prev = entry.view;
      const same = prev !== null && prev.frame.left === next.left && prev.frame.width === next.width && prev.frame.height === next.height && prev.photo === entry.act.photo && prev.side === entry.act.side && prev.mirror === entry.act.mirror;
      const view: PhotoView = same
        ? prev
        : {
            key: entry.act.id,
            photo: entry.act.photo!,
            side: entry.act.side,
            mirror: entry.act.mirror,
            frame: next,
            x: prev?.x ?? motionValue(0),
            y: prev?.y ?? motionValue(0),
            scale: prev?.scale ?? motionValue(1),
            rotate: prev?.rotate ?? motionValue(0),
            opacity: prev?.opacity ?? motionValue(0),
          };
      if (!same || this.photoViews[views.length] !== view) changed = true;
      entry.view = view;
      views.push(view);
      layers.push({ act: entry.act, frame: view.frame, pose: { x: 0, y: 0, scale: 1, rotate: 0, opacity: 0 } });
    }
    this.scene.photos = layers;
    if (!changed) return;
    this.photoViews = views.length ? views : EMPTY;
    this.emit();
  }

  private emit(): void {
    for (const cb of this.listeners) cb();
  }

  /** For useSyncExternalStore: the photo layers (a new array only when a layer changed) and the mode. */
  readonly subscribe = (cb: () => void): (() => void) => {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  };
  readonly getPhotos = (): readonly PhotoView[] => this.photoViews;
  static readonly noPhotos = (): readonly PhotoView[] => EMPTY;
  /** True when the sky holds one settled frame: reduced motion, or a device too slow to move it. */
  readonly getStill = (): boolean => this.scene.still;

  // ---------------------------------------------------------------- Nebula at work

  /** See docs/decisions/WT-58.md for the contract. `el` undefined: not given; null: given but gone. */
  readonly setWork = (state: SkyWork, el?: Element | null): void => {
    // Before the engine has started (a child's mount effect runs before the provider's), keep the
    // call and make it at start: the last one wins, as always.
    this.wanted = { state, el };
    if (!this.boxes) return;
    let target: Watched | null | undefined;
    if (el === undefined) target = undefined;
    else if (el === null) target = null;
    else if (el === this.workEl && this.scene.work.target) target = this.scene.work.target;
    else {
      this.workStop?.();
      const { record, stop } = this.boxes.watch(el);
      this.workStop = stop;
      this.workEl = el;
      target = record;
    }
    this.scene.work = nextWork(this.scene.work, state, target, this.scene.time);
    if (this.scene.work.target === null) {
      this.workStop?.();
      this.workStop = null;
      this.workEl = null;
    }
  };

  // ---------------------------------------------------------------- the arrival at Nebula

  /**
   * The first arrival at Nebula in a session (MOTION.md §9a): the dust turns round `el` (the
   * composer's bar) and closes to a ring on its edge, and the field turns with it. Nothing under
   * reduced motion or on a still sky. An event: call it once, when the composer has landed.
   */
  readonly arrive = (el: Element | null): void => {
    if (!el || !this.boxes || this.scene.still) return;
    this.arrivalStop?.();
    const { record, stop } = this.boxes.watch(el);
    this.arrivalStop = stop;
    this.scene.arrival = createArrival(record, this.scene.dust.n, this.scene.time);
    this.arrivalCount++;
    this.busy = true;
  };

  // ---------------------------------------------------------------- debug

  private readonly debug: SkyDebug = {
    stats: () => ({ frames: this.stats.frames, avgMs: this.stats.frames ? this.stats.sum / this.stats.frames : 0, maxMs: this.stats.max, lastMs: this.stats.last }),
    resetStats: () => {
      Object.assign(this.stats, createStats());
    },
    lean: () => {
      const { leanX, leanY } = this.signals.store;
      return {
        far: [leanOffset(0, leanX.x), leanOffset(0, leanY.x)],
        mid: [leanOffset(1, leanX.x), leanOffset(1, leanY.x)],
        near: [leanOffset(2, leanX.x), leanOffset(2, leanY.x)],
      };
    },
    sample: () => {
      const { field, stars } = this.scene;
      const pose = lastPose();
      const at: [number, number] = [0, 0];
      const out: { index: number; depth: number; x: number; y: number }[] = [];
      for (const depth of [0, 1, 2] as Depth[]) {
        // The brightest star of this depth that is well inside the window.
        let best = -1;
        for (let i = 0; i < stars; i++) {
          if (field.depth[i] !== depth || !placeStar(field, i, pose, at)) continue;
          if (at[0] < pose.viewW * 0.2 || at[0] > pose.viewW * 0.8 || at[1] < pose.viewH * 0.2 || at[1] > pose.viewH * 0.8) continue;
          if (best < 0 || field.alpha[i]! > field.alpha[best]!) best = i;
        }
        if (best >= 0 && placeStar(field, best, pose, at)) out.push({ index: best, depth, x: Math.round(at[0] * pose.dpr), y: Math.round(at[1] * pose.dpr) });
      }
      return out;
    },
    star: (index) => {
      const pose = lastPose();
      const at: [number, number] = [0, 0];
      return placeStar(this.scene.field, index, pose, at) ? { x: Math.round(at[0] * pose.dpr), y: Math.round(at[1] * pose.dpr) } : null;
    },
    state: () => ({
      mode: this.scene.still ? "still" : this.running ? "live" : "paused",
      work: this.scene.work.state,
      active: this.scene.active?.id ?? null,
      stars: this.scene.stars,
      drawn: this.scene.drawn,
      dust: Math.min(this.scene.dust.n, Math.round((this.scene.viewW * this.scene.viewH) / 1500)),
      quality: this.scene.quality.level,
      canvas: [this.canvas?.width ?? 0, this.canvas?.height ?? 0],
      ratio: this.scene.dpr,
      photos: this.photoViews.length,
      travel: this.scene.travel.to,
    }),
    arrival: () => {
      const a = this.scene.arrival;
      const count = this.arrivalCount;
      if (!a) return { phase: null, turnDeg: 0, zoom: 1, since: 0, count };
      return { phase: a.at < 0 ? "wait" : a.phase, turnDeg: (a.turn.x * 180) / Math.PI, zoom: a.zoom.x, since: a.at < 0 ? 0 : this.scene.time - a.at, count };
    },
    dust: () => {
      const { dust, viewW, viewH } = this.scene;
      const n = Math.min(dust.n, Math.round((viewW * viewH) / DUST.area));
      const out: number[] = [];
      for (let i = 0; i < n; i++) out.push(dust.x[i]!, dust.y[i]!);
      return out;
    },
  };

  private exposeDebug(): void {
    window.__glintSky = this.debug;
  }

  /** The depth table, for the dev page. */
  static readonly depths = DEPTHS;
}
