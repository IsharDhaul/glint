"use client";

// Route changes (docs/design/MOTION.md §8): the sky stays mounted and the page content crossfades
// over `base` with React's <ViewTransition>. Without browser support the route changes instantly.
// Inside one shell the shell stays: between /nebula and a chat, or one chat and another, the page
// does not crossfade; the shell's own part does (SkyPart), so only the thread fades (WT-73).

import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState, ViewTransition } from "react";

/** The shell a path is drawn in: every path under /nebula is Nebula's one shell; any other path is its own. */
export function shellOf(path: string): string {
  return path === "/nebula" || path.startsWith("/nebula/") ? "/nebula" : path;
}

/** Whether a change of path crossfades the page: only between two shells. */
export const crossfades = (from: string, to: string): boolean => shellOf(from) !== shellOf(to);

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
  // Where the page was scrolled when the reader last clicked: the page being left fades out there,
  // not at the top (sky.css reads --sky-left-at). A click is the moment before a navigation; the
  // property is written only when the scroll position has changed since the last one.
  useEffect(() => {
    let last = -1;
    const note = () => {
      const at = Math.round(window.scrollY);
      if (at === last) return;
      last = at;
      document.documentElement.style.setProperty("--sky-left-at", `${at}px`);
    };
    document.addEventListener("click", note, true);
    return () => document.removeEventListener("click", note, true);
  }, []);
  return (
    <ViewTransition update={crossfades(shown, pathname) ? "sky-page" : "none"} enter="none" exit="none" default="none">
      {children}
    </ViewTransition>
  );
}

/**
 * A part of a shell that crossfades when `part` changes (the open chat, in Nebula's shell), and
 * on no other update: the rest of the shell stays put. The same `base` crossfade as a page's.
 */
export function SkyPart({ part, children }: { part: string | null; children: ReactNode }) {
  const [shown, setShown] = useState(part);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one render per change of part, on purpose
    setShown(part);
  }, [part]);
  return (
    <ViewTransition update={shown === part ? "none" : "sky-part"} enter="none" exit="none" default="none">
      {children}
    </ViewTransition>
  );
}
