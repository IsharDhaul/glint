"use client";

import Image from "next/image";
import { ViewTransition, type ReactNode } from "react";
import { FOREST, forestSrc, type ForestPhoto } from "@/lib/forest";
import { useReducedMotion } from "@/components/ui/motion";

/**
 * A forest photo behind content, always under a shade so text passes contrast (HANDOFF.md §4).
 * The photo is decoration: its alt is empty and the content carries the meaning.
 * - shade "header": dark at the top, clearing, then fading into the ground (page headers, hero).
 * - shade "tile": an even wash (product panels floating on a photo).
 * - shade "side": dark on the left for text, the photo showing on the right (statement bands).
 * - shade "closing": the ground at the top, the photo below.
 * An optional looping video replaces the still when motion is allowed; the still is its poster
 * and the fallback, so the page works without it.
 */
export type Shade = "header" | "tile" | "side" | "closing";

export function Backdrop({
  photo,
  shade = "tile",
  video,
  priority = false,
  sizes = "100vw",
  drift = false,
  shared = false,
  className = "",
  children,
}: {
  photo: ForestPhoto;
  shade?: Shade;
  /** A muted, looping clip of the same scene (WebM or MP4). Skipped under reduced motion. */
  video?: string;
  /** Load eagerly: only for the first screen (the Home hero, a page header). */
  priority?: boolean;
  /** How wide the photo is drawn, for next/image (default: the full viewport). */
  sizes?: string;
  /** One slow push into the photo, then it holds (the Home hero). Never loops; off under reduced motion. */
  drift?: boolean;
  /** Morph this photo into the same photo on the next page (a step on Home into that page's header). One per photo per page. */
  shared?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  const reduced = useReducedMotion();
  const frame = (
    <div data-forest={photo} title={undefined} className={`relative isolate overflow-hidden ${className}`}>
      <Image src={forestSrc(photo)} alt="" fill sizes={sizes} priority={priority} className={`-z-20 object-cover ${drift ? "forest-drift" : ""}`} data-forest-label={FOREST[photo]} />
      {video && !reduced && (
        <video aria-hidden autoPlay muted loop playsInline preload="none" poster={forestSrc(photo)} className="absolute inset-0 -z-20 size-full object-cover">
          <source src={video} />
        </video>
      )}
      <div aria-hidden className={`shade-${shade} absolute inset-0 -z-10`} />
      {children}
    </div>
  );
  return shared ? <ViewTransition name={`forest-${photo}`}>{frame}</ViewTransition> : frame;
}
