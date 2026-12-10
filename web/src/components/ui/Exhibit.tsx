"use client";

import { animate, motion, type MotionValue, motionValue, useMotionValue, useMotionValueEvent, useTransform } from "motion/react";
import Link from "next/link";
import { createContext, type ReactNode, useContext, useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { tiltToward, TILT } from "@/components/home/tilt";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { useReducedMotion } from "@/components/ui/motion";
import { DURATION, SPRING, type SpringName } from "@/lib/motion/tokens";

// An exhibit on Home (docs/design/MOTION.md §7): a sample of real work that grows under the
// cursor. One exhibit is lifted at a time; the others recede. Everything that moves is a motion
// value on a transform or an opacity, so nothing lays out and nothing re-renders per frame.
//
//   hover (after 60 ms of intent)  lift 1.035 on `lift`, tilt toward the cursor on `tilt`, a 280 px
//                                  spotlight and a 1 px edge light follow it, the sample plays once,
//                                  the others drop to 0.7 and 0.985
//   leave                          everything returns on `settle`; the sample holds its end state
//   press                          0.99 for `instant`, then the link opens
//   keyboard focus                 lift, spotlight centred, play, others recede; no tilt
//   touch                          no hover; the sample plays when 60% of it is in view
//   reduced motion                 the border and the shadow's opacity change; the sample is at its end
//
// The sky answers through useSkyFocus: dust gathers on the active exhibit and its constellation draws.

/** Which exhibit is lifted (its id), shared by every exhibit on the page. */
const Lifted = createContext<MotionValue<string | null> | null>(null);
/** Outside a group nothing is ever lifted. */
const NONE = motionValue<string | null>(null);

/** Wrap the exhibits of one page, so that lifting one makes the others recede. */
export function ExhibitGroup({ children }: { children: ReactNode }) {
  const lifted = useMotionValue<string | null>(null);
  return <Lifted.Provider value={lifted}>{children}</Lifted.Provider>;
}

/** Whether the sample shows its end state: true before hydration, under reduced motion, and once played. */
const Played = createContext(true);
export const useExhibitPlayed = () => useContext(Played);

/** The intent delay before a hover lifts an exhibit, ms (MOTION.md §7). */
export const HOVER_INTENT_MS = 60;
/** How long an exhibit must sit 60% in view, with a mouse that never touches it, before it plays anyway. */
export const DWELL_MS = 900;

const LIFT = 1.035;
const RECEDE = { opacity: 0.7, scale: 0.985 } as const;
const PRESS = 0.99;

// The lights, in oklch so they fade without greying in the middle. The edge layer shows only its
// 1 px border: its content box is masked out of its border box.
const SPOTLIGHT = "radial-gradient(closest-side in oklch, color-mix(in oklab, var(--brand-soft) 16%, transparent), transparent)";
const EDGE_LIGHT = "radial-gradient(closest-side in oklch, color-mix(in oklab, var(--hand) 70%, transparent), transparent)";
const EDGE_MASK = {
  maskImage: "linear-gradient(in oklch, var(--ink) 0 0), linear-gradient(in oklch, var(--ink) 0 0)",
  maskClip: "content-box, border-box",
  maskComposite: "exclude",
} as const;

const spring = (name: SpringName) => ({ type: "spring" as const, ...SPRING[name] });
const noSubscribe = () => () => {};

export function Exhibit({
  href,
  label,
  children,
  className = "",
  testId,
}: {
  /** Where pressing the exhibit goes. */
  href: string;
  /** The link's name ("Open the screener with Quality compounders"). */
  label: string;
  children: ReactNode;
  className?: string;
  testId?: string;
}) {
  const id = useId();
  const outer = useRef<HTMLDivElement>(null);
  const lifted = useContext(Lifted);
  const reduced = useReducedMotion();
  // After hydration the start state can show; on the server and before it, the end state.
  const hydrated = useSyncExternalStore(noSubscribe, () => true, () => false);
  const [played, setPlayed] = useState(false);
  const armed = hydrated && !reduced;
  useSkyFocus(outer);

  // Hydrated while already on screen (a reload that kept its scroll): it stays played, before the
  // first paint, so the sample never empties and fills again.
  useLayoutEffect(() => {
    if (!armed || played) return;
    const r = outer.current?.getBoundingClientRect();
    // Seen already: at least 40% of it on screen (one only peeking in at the bottom still plays).
    if (r && Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0) > r.height * 0.4) setPlayed(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [armed]);

  const scale = useMotionValue(1);
  const rotateX = useMotionValue(0);
  const rotateY = useMotionValue(0);
  const depth = useMotionValue(0);
  const lit = useMotionValue(0);
  const dim = useMotionValue(1);
  const spotX = useMotionValue(0);
  const spotY = useMotionValue(0);
  const z = useTransform(lit, (v) => (v > 0.01 ? 2 : 1));

  // Live state kept in refs: events read it, nothing renders from it.
  const state = useRef({ active: false, hover: false, focus: false, timer: 0, at: null as null | { x: number; y: number; w: number; h: number } });

  const go = (mv: MotionValue<number>, to: number, how: SpringName | "instant") =>
    animate(mv, to, how === "instant" ? { duration: DURATION.instant / 1000, ease: "linear" } : spring(how));

  const lift = (how: "hover" | "focus") => {
    const s = state.current;
    if (!s.active) {
      s.active = true;
      lifted?.set(id);
      if (outer.current) outer.current.dataset.active = "true";
    }
    setPlayed(true);
    go(lit, 1, "lift");
    go(dim, 1, "lift");
    if (reduced) return;
    go(scale, LIFT, "lift");
    go(depth, TILT.depth, "lift");
    if (how === "focus") {
      // Keyboard focus: the spotlight sits in the middle and nothing turns.
      const el = outer.current;
      if (el) {
        spotX.set(el.offsetWidth / 2);
        spotY.set(el.offsetHeight / 2);
      }
      go(rotateX, 0, "tilt");
      go(rotateY, 0, "tilt");
    } else if (s.at) {
      // A pointer that came to rest before the intent delay still gets its turn.
      const t = tiltToward(s.at.x, s.at.y, s.at.w, s.at.h);
      go(rotateX, t.rotateX, "tilt");
      go(rotateY, t.rotateY, "tilt");
    }
  };

  /** Back to rest. `force`: even while hovered or focused (another exhibit took the lift). */
  const settle = (force = false) => {
    const s = state.current;
    if (!s.active || (!force && (s.hover || s.focus))) return;
    s.active = false;
    if (lifted?.get() === id) lifted.set(null);
    if (outer.current) delete outer.current.dataset.active;
    for (const [mv, to] of [
      [scale, 1],
      [rotateX, 0],
      [rotateY, 0],
      [depth, 0],
      [lit, 0],
    ] as const)
      go(mv, to, "settle");
  };

  // Another exhibit lifted: this one recedes. None lifted: it comes back.
  useMotionValueEvent(lifted ?? NONE, "change", (v) => {
    if (!lifted) return;
    const back = typeof v === "string" && v !== id;
    if (state.current.active) {
      if (!back) return;
      // One lifted at a time: focused here, then hovered there, this one settles and recedes.
      settle(true);
    }
    go(dim, back ? RECEDE.opacity : 1, back ? "lift" : "settle");
    if (!reduced) go(scale, back ? RECEDE.scale : 1, back ? "lift" : "settle");
  });

  // Touch plays at 60% in view. A mouse that never comes near it plays after a short dwell, so
  // nobody is left looking at an empty sample (an addition to MOTION.md §7, docs/decisions/WT-59.md).
  useEffect(() => {
    const el = outer.current;
    if (!el || !armed || played || typeof IntersectionObserver !== "function") return;
    const touch = matchMedia("(hover: none)").matches;
    let timer = 0;
    const io = new IntersectionObserver(
      ([entry]) => {
        window.clearTimeout(timer);
        if (entry?.isIntersecting) timer = window.setTimeout(() => setPlayed(true), touch ? 0 : DWELL_MS);
      },
      { threshold: 0.6 },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      window.clearTimeout(timer);
    };
  }, [armed, played]);

  useEffect(() => () => window.clearTimeout(state.current.timer), []);

  const fine = (e: React.PointerEvent) => e.pointerType !== "touch";

  const onPointerEnter = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!fine(e)) return;
    const s = state.current;
    s.hover = true;
    window.clearTimeout(s.timer);
    s.timer = window.setTimeout(() => s.hover && lift("hover"), HOVER_INTENT_MS);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!fine(e) || reduced) return;
    // One read of the untransformed wrapper's box per event: event time, never inside a frame.
    const box = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - box.left;
    const y = e.clientY - box.top;
    state.current.at = { x, y, w: box.width, h: box.height };
    go(spotX, x, "tilt");
    go(spotY, y, "tilt");
    if (!state.current.active) return;
    const t = tiltToward(x, y, box.width, box.height);
    go(rotateX, t.rotateX, "tilt");
    go(rotateY, t.rotateY, "tilt");
  };

  const onPointerLeave = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!fine(e)) return;
    const s = state.current;
    s.hover = false;
    s.at = null;
    window.clearTimeout(s.timer);
    settle();
  };

  const onPointerDown = () => {
    if (!reduced) go(scale, PRESS, "instant");
  };
  const onPointerUp = () => {
    if (!reduced) go(scale, state.current.active ? LIFT : 1, "lift");
  };

  const onFocus = (e: React.FocusEvent<HTMLDivElement>) => {
    if (!e.target.matches(":focus-visible")) return;
    state.current.focus = true;
    lift("focus");
  };
  const onBlur = () => {
    state.current.focus = false;
    settle();
  };

  // Under reduced motion nothing follows the cursor, so the lights stay off.
  const spotStyle = { x: spotX, y: spotY, opacity: reduced ? 0 : lit };

  return (
    <div
      ref={outer}
      data-exhibit
      data-armed={armed ? "true" : undefined}
      data-played={!armed || played ? "true" : undefined}
      data-testid={testId}
      onPointerEnter={onPointerEnter}
      onPointerMove={onPointerMove}
      onPointerLeave={onPointerLeave}
      onPointerDown={onPointerDown}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onFocus={onFocus}
      onBlur={onBlur}
      className={`exhibit group/exhibit relative [perspective:1200px] ${className}`}
    >
      <motion.div style={{ scale, rotateX, rotateY, opacity: dim, zIndex: z }} className="relative rounded-tile [transform-style:preserve-3d]">
        {/* The deeper shadow of a lifted exhibit: its own layer, so only its opacity changes. */}
        <motion.div aria-hidden style={{ opacity: lit }} className="pointer-events-none absolute inset-0 rounded-tile shadow-lift" />
        <div className="relative rounded-tile [transform-style:preserve-3d] bg-raised-sky shadow-card ring-1 ring-line transition-[box-shadow] duration-(--dur-fast) ease-(--ease-standard) group-data-active/exhibit:ring-line-strong">
          {/* Spotlight: a soft 280 px light under the cursor, clipped to the exhibit. */}
          <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden rounded-tile">
            <motion.div
              style={{ ...spotStyle, backgroundImage: SPOTLIGHT }}
              className="absolute -top-(--spot) -left-(--spot) size-[calc(var(--spot)*2)] rounded-full [--spot:280px]"
            />
          </div>
          {/* Edge light: the same light, seen only on the 1 px border nearest the cursor. */}
          <div aria-hidden style={EDGE_MASK} className="pointer-events-none absolute inset-0 overflow-hidden rounded-tile p-px">
            <motion.div
              style={{ ...spotStyle, backgroundImage: EDGE_LIGHT }}
              className="absolute -top-(--spot) -left-(--spot) size-[calc(var(--spot)*2)] rounded-full [--spot:180px]"
            />
          </div>
          {/* The panel sits nearer than its frame while lifted, so it parallaxes against the border.
              The whole exhibit is one link (below), so the panel takes no pointer of its own. */}
          <motion.div style={{ z: depth }} className="pointer-events-none relative">
            <Played.Provider value={!armed || played}>{children}</Played.Provider>
          </motion.div>
          <Link href={href} aria-label={label} className="absolute inset-0 z-10 rounded-tile" />
        </div>
      </motion.div>
    </div>
  );
}
