// Acts and photo layers (docs/design/MOTION.md §4 and §5). Scroll is one timeline cut into acts;
// an act may bring one of the four photographs with it. Pure: an act's cached box and the signals
// in, a pose (translate, scale, rotate, opacity) out. The DOM layers that wear the pose are in
// SkyPhotos; nothing here touches them.

import type { Box } from "@/lib/motion/boxes";
import type { ActRange } from "@/lib/motion/signals";
import { clamp } from "@/lib/motion/spring";
import type { SkyImage } from "@/lib/sky";
import { PHOTO_DEPTH } from "@/components/sky/draw/field";

export type PhotoSide = "top" | "bottom" | "left" | "right";

/** `header`: on screen at the top of the page, so its act starts at scroll 0. `section`: further down. */
export type ActKind = "header" | "section";

export const PHOTO = {
  /** Strength on data pages; the home page passes 0.16 (MOTION.md §4). */
  strength: 0.14,
  home: 0.16,
  /** Scale grows by this much across the act. */
  scale: 0.08,
  /** Degrees turned across the act (side photos only: a full-width band would show its corners). */
  rotate: 1.5,
  /** Breathing: this much either way, over this many seconds. */
  breath: 0.012,
  breathSeconds: 25,
  /** A section's photo fades in over the first 40% of its act and out over the last 28%. */
  fadeIn: 0.4,
  fadeOut: 0.72,
} as const;

/** An act as the frame sees it: what a page declared, plus its cached box. */
export interface Act {
  id: string;
  kind: ActKind;
  /** The photo this act brings, or null for stars only. */
  photo: SkyImage | null;
  side: PhotoSide;
  /** Opacity at full strength. */
  strength: number;
  /** Flip the photo left to right (MOTION.md §5, act 4: "Orion returns, mirrored"). */
  mirror: boolean;
  /** Which way it turns across the act. */
  turn: 1 | -1;
  /** The fraction of page scroll the layer moves by, 0.55 to 0.66. */
  rate: number;
  /** The act's stretch of page, in page coordinates, from the cache. */
  box: Box;
  /** The box has been measured. */
  has: boolean;
}

/** The scroll rate for the nth photo layer: the header is furthest back, the rest step forward. */
export function photoRate(index: number): number {
  const steps = [PHOTO_DEPTH.scrollMin, 0.6, 0.63, PHOTO_DEPTH.scrollMax];
  return index <= 0 ? steps[0]! : steps[1 + ((index - 1) % 3)]!;
}

/** The scroll range over which an act's progress runs 0 to 1. */
export function actRange(act: Pick<Act, "id" | "kind" | "box">, viewH: number): ActRange {
  const bottom = act.box.y + act.box.h;
  // A header is on screen from the start: its act is the scroll that takes it off the top.
  if (act.kind === "header") return { id: act.id, start: 0, end: Math.max(1, bottom) };
  // A section's act runs from its top entering at the bottom of the window to its bottom leaving at the top.
  return { id: act.id, start: Math.max(0, act.box.y - viewH), end: Math.max(1, bottom) };
}

/** How much of its strength a photo shows at act progress `p`. */
export function photoEnvelope(kind: ActKind, p: number): number {
  const x = clamp(p, 0, 1);
  // The header's photo is at full strength at the top and gone by the end of its act.
  if (kind === "header") return 1 - x;
  if (x < PHOTO.fadeIn) return x / PHOTO.fadeIn;
  if (x > PHOTO.fadeOut) return (1 - x) / (1 - PHOTO.fadeOut);
  return 1;
}

/** Where a photo layer's box sits in the window before its pose: left edge, width, height. CSS px. */
export interface PhotoFrame {
  left: number;
  width: number;
  height: number;
}

export function photoFrame(act: Pick<Act, "side" | "box">, viewW: number, viewH: number): PhotoFrame {
  if (act.side === "top" || act.side === "bottom") {
    // A band exactly over the stretch of page it sits behind: the same box the still photo has
    // (components/ui/Backdrop), so the moving one takes over from it without a jump. Its side
    // edges are feathered in sky.css, so leaning never shows a hard edge.
    return { left: 0, width: viewW, height: Math.round(clamp(act.box.h, 1, Math.max(320, viewH * 1.2))) };
  }
  // A side photo: about three fifths of the window, bleeding a little off its edge; on a narrow
  // window it spans it.
  const narrow = viewW < 768;
  const width = Math.round(narrow ? viewW * 1.1 : Math.min(viewW * 0.62, 980));
  const left = narrow ? (viewW - width) / 2 : act.side === "left" ? -width * 0.12 : viewW - width * 0.88;
  return { left: Math.round(left), width, height: width };
}

/** What the pose needs from the signals this frame. */
export interface PoseInput {
  /** Scroll through the scroll spring, px. */
  scroll: number;
  /** The pointer through the follow spring, -0.5 to 0.5. */
  leanX: number;
  leanY: number;
  viewH: number;
  /** Seconds, for the breath. */
  time: number;
}

export interface PhotoPose {
  x: number;
  y: number;
  scale: number;
  rotate: number;
  opacity: number;
}

/**
 * A photo layer's pose this frame. Moving (`still` false): it drifts at its own rate, leans up to
 * 40 px toward the cursor, grows and turns across its act, breathes, and follows its opacity
 * curve. Still (`still` true, reduced motion): its final state, where the layer sits in the page
 * itself and scrolls with it: in place over its act, full strength, no lean, no growth, no turn.
 * `index` only offsets the breath so two photos never breathe together.
 */
export function photoPose(act: Act, frame: PhotoFrame, input: PoseInput, still: boolean, index: number, out: PhotoPose): PhotoPose {
  const centred = act.side === "left" || act.side === "right" || act.side === "bottom";
  // Where the layer's top sits in the page when it is exactly over its act.
  const home = centred ? act.box.y + act.box.h / 2 - frame.height / 2 : act.box.y;
  if (still) {
    out.x = 0;
    out.y = home;
    out.scale = 1;
    out.rotate = 0;
    out.opacity = act.has ? act.strength : 0;
    return out;
  }
  const range = actRange(act, input.viewH);
  const p = clamp((input.scroll - range.start) / (range.end - range.start), 0, 1);
  // No fade-in of its own: the header's photo takes over from the still one already on screen
  // (components/ui/Backdrop), at the same strength, so the swap is not seen.
  const opacity = act.has ? act.strength * photoEnvelope(act.kind, p) : 0;
  out.opacity = opacity < 0.002 ? 0 : opacity;
  // A header is aligned with its band at the top of the page; anything else is aligned when its
  // act is centred in the window. Either way it then moves `rate` px for each px of scroll.
  const aligned = act.kind === "header" ? 0 : act.box.y + act.box.h / 2 - input.viewH / 2;
  out.x = 2 * clamp(input.leanX, -0.5, 0.5) * PHOTO_DEPTH.lean;
  out.y = home - aligned - (input.scroll - aligned) * act.rate + 2 * clamp(input.leanY, -0.5, 0.5) * PHOTO_DEPTH.lean;
  out.scale = (1 + PHOTO.scale * p) * (1 + PHOTO.breath * Math.sin((input.time * Math.PI * 2) / PHOTO.breathSeconds + index * 2.1));
  out.rotate = act.side === "left" || act.side === "right" ? act.turn * PHOTO.rotate * p : 0;
  return out;
}
