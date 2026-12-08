"use client";

import Image from "next/image";
import { ViewTransition, type ReactNode } from "react";
import { skySrc, type Place } from "@/lib/sky";
import { useReducedMotion } from "@/components/ui/motion";

/**
 * The still sky behind content (docs/design/DUNE.md §3 and §6). WT-58 makes it move; until then
 * it holds still. The sky is decoration: the photo's alt is empty and the content carries the
 * meaning.
 * - shade "header": the Cliffs at 14%, screened onto the ground with a top and bottom fade, over
 *   a CSS star field (page headers, the home hero). Text stays ≥ 4.5:1 against its brightest pixel.
 * - shade "tile", "side", "closing": no photo. The band keeps its place as a card over the star
 *   field, so a page that framed a panel with a photo in Lamplight still frames it.
 * `place` names the band (for `data-backdrop` and the shared-element morph), not a picture.
 * An optional looping video replaces the still header when motion is allowed (DUNE.md §6: the
 * Cosmic Cliffs fly-through, if it is ever made); the still is its poster and the fallback.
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
  /** The band this is (a Lamplight place name). It no longer picks a photo. */
  photo?: Place;
  shade?: Shade;
  /** A muted, looping clip of the Cliffs (WebM or MP4). Header only; skipped under reduced motion. */
  video?: string;
  /** Load the photo eagerly: only for the first screen (the home hero, a page header). */
  priority?: boolean;
  /** How wide the photo is drawn, for next/image (default: the full viewport). */
  sizes?: string;
  /** One slow push into the photo, then it holds (the home hero). Never loops; off under reduced motion. */
  drift?: boolean;
  /** Morph this band into the band of the same name on the next page. One per name per page. */
  shared?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  const reduced = useReducedMotion();
  const header = shade === "header";
  const frame = (
    <div
      data-backdrop={photo}
      data-shade={shade}
      // isolate + an opaque ground: the photo's `screen` blend needs the ground behind it, not a
      // transparent parent (WT-57 brief, gotchas).
      className={`relative isolate overflow-hidden ${header ? "bg-ground" : "bg-paper-sky ring-1 ring-line"} ${className}`}
    >
      <div aria-hidden className={`sky-stars absolute inset-0 -z-20 ${header ? "" : "sky-stars-quiet"}`} />
      {header && (
        <>
          {/* One sky layer at a time: a video over the still would screen twice, at double strength. */}
          {!(video && !reduced) && <Image src={skySrc("cliffs")} alt="" fill sizes={sizes} priority={priority} className={`sky-photo -z-10 object-cover ${drift ? "sky-drift" : ""}`} />}
          {video && !reduced && (
            <video aria-hidden autoPlay muted loop playsInline preload="none" poster={skySrc("cliffs")} className="sky-photo absolute inset-0 -z-10 size-full object-cover">
              <source src={video} />
            </video>
          )}
        </>
      )}
      {children}
    </div>
  );
  return shared && photo ? <ViewTransition name={`sky-${photo}`}>{frame}</ViewTransition> : frame;
}
