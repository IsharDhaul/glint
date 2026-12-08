"use client";

// Route changes (docs/design/MOTION.md §8): the sky stays mounted and the page content crossfades
// over `base` with React's <ViewTransition>. Without browser support the route changes instantly.

import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState, ViewTransition } from "react";

/**
 * Wraps the page in the root layout. The crossfade is for a change of route only: a transition
 * inside a page (a filter, a deferred value, a Suspense reveal) must not fade the whole page, so
 * the boundary answers an update only in the one render where the path has just changed.
 */
export function SkyPage({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [shown, setShown] = useState(pathname);
  useEffect(() => {
    // After the new route has committed, stop answering updates until the next route change. The
    // second render is the point: the boundary's `update` has to change back once the route is in.
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one render per route change, on purpose
    setShown(pathname);
  }, [pathname]);
  return (
    <ViewTransition update={shown === pathname ? "none" : "sky-page"} enter="none" exit="none" default="none">
      {children}
    </ViewTransition>
  );
}
