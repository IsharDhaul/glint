"use client";

// The photo layers (docs/design/MOTION.md §4): the graded telescope images as DOM, screened onto
// the ground, each driven by motion values the loop writes (transform and opacity only). React
// renders a layer when an act brings one and never again while it moves.

import { motion } from "motion/react";
import Image from "next/image";
import { useSyncExternalStore } from "react";
import { skySrc } from "@/lib/sky";
import { SkyEngine } from "@/components/sky/engine";
import { useSkyEngine } from "@/components/sky/SkyProvider";

const subscribeNothing = () => () => {};

export function SkyPhotos() {
  const engine = useSkyEngine();
  const photos = useSyncExternalStore(engine?.subscribe ?? subscribeNothing, engine?.getPhotos ?? SkyEngine.noPhotos, SkyEngine.noPhotos);
  return photos.map((p) => (
    <motion.div
      key={p.key}
      className="sky-layer"
      data-sky-photo={p.photo}
      data-side={p.side}
      style={{ left: p.frame.left, width: p.frame.width, height: p.frame.height, x: p.x, y: p.y, scale: p.scale, rotate: p.rotate, opacity: p.opacity }}
    >
      {/* Decoration: empty alt. The Cliffs are on the first screen of every page, so they load first; the rest arrive when a page asks for them. */}
      <Image
        src={skySrc(p.photo)}
        alt=""
        fill
        draggable={false}
        priority={p.photo === "cliffs"}
        sizes={p.side === "top" || p.side === "bottom" ? "100vw" : "(min-width: 48rem) 62vw, 110vw"}
        className={p.mirror ? "-scale-x-100" : undefined}
      />
    </motion.div>
  ));
}
