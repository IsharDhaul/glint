"use client";

// The sky itself: one element behind every route (docs/design/MOTION.md §4), mounted once in the
// root layout. Decoration only: aria-hidden, nothing focusable, no pointer events.
//
// It spans the page so that, under reduced motion, the photo layers can sit in the page and scroll
// with it natively (.sky-page). While the sky moves they sit in the sticky frame with the canvas
// (.sky-view) and the loop places them. One or the other, never both.

import { SkyCanvas } from "@/components/sky/SkyCanvas";
import { SkyPhotos } from "@/components/sky/SkyPhotos";
import { useSkyStill } from "@/components/sky/SkyProvider";

export function Sky() {
  const still = useSkyStill();
  return (
    <div className="sky" aria-hidden="true" data-sky-root="">
      <div className="sky-page">{still && <SkyPhotos />}</div>
      <SkyCanvas>{!still && <SkyPhotos />}</SkyCanvas>
    </div>
  );
}
