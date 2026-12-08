"use client";

// A page declares its acts (docs/design/MOTION.md §5). Scroll is one timeline cut into acts; each
// act is a stretch of the page and may bring one of the four photographs. A page that declares
// nothing gets the default, "header then body": the Cliffs behind its header band, stars below.

import type { MotionValue } from "motion/react";
import { type RefObject, useEffect, useRef } from "react";
import type { SkyImage } from "@/lib/sky";
import type { ActKind, PhotoSide } from "@/components/sky/acts";
import { useSkyEngine, useSkyMotion } from "@/components/sky/SkyProvider";

export interface SkyActDecl {
  /** Unique on the page; also the name its progress is published under (useSkyActProgress). */
  id: string;
  /** The stretch of page the act covers. */
  ref: RefObject<Element | null>;
  /** `header`: on screen at the top of the page. `section` (the default): further down. */
  kind?: ActKind;
  /** The photograph the act brings; none for stars only. */
  photo?: SkyImage | null;
  /** Where the photo sits. Default: `top` for a header, else alternating left and right. */
  side?: PhotoSide;
  /** Opacity at full strength. Default 0.14 (data pages); the home page passes PHOTO.home, 0.16. */
  strength?: number;
  /** Flip the photo left to right. */
  mirror?: boolean;
  /** Which way a side photo turns across the act. */
  turn?: 1 | -1;
}

const signature = (acts: readonly SkyActDecl[]): string => acts.map((a) => [a.id, a.kind, a.photo, a.side, a.strength, a.mirror, a.turn].join(":")).join("|");

/**
 * Declare this page's acts, top to bottom. They replace the default while the component is
 * mounted, and they open the page's body to the sky (see useSkyOpen): a page that places photos
 * and exhibits has put its figures on cards. The list is read when its contents change, so an inline array is fine; an empty list
 * leaves the default in place.
 */
export function useSkyActs(acts: readonly SkyActDecl[]): void {
  const engine = useSkyEngine();
  const latest = useRef(acts);
  useEffect(() => {
    latest.current = acts;
  });
  const key = signature(acts);
  useEffect(() => {
    // An empty list declares nothing: the page keeps the default.
    if (!engine || latest.current.length === 0) return;
    return engine.declareActs(latest.current.map(({ ref, ...rest }) => ({ ...rest, el: ref.current })));
  }, [engine, key]);
}

/**
 * Open this page's body to the sky. By default a page's body, below its header band, is shaded at
 * a card's strength (86%, docs/design/DUNE.md §3), because a real figure must never sit straight
 * on the sky. Call this once every figure on the page sits on a card or a well. A page that
 * declares acts with useSkyActs has already opened its body.
 */
export function useSkyOpen(): void {
  const engine = useSkyEngine();
  useEffect(() => engine?.openBody(), [engine]);
}

/**
 * One act's progress, 0 to 1, smoothed by the scroll spring: a motion value for transforms and
 * opacity. `body` is always there (from the end of the header to the end of the page); `header`
 * is there on any page with a header band. Null without a provider.
 */
export function useSkyActProgress(id: string): MotionValue<number> | null {
  return useSkyMotion()?.act(id) ?? null;
}
