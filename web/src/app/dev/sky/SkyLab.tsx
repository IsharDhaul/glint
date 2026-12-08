"use client";

import { motion, useTransform } from "motion/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { PHOTO } from "@/components/sky/acts";
import { type SkyWork, useSky } from "@/components/sky/SkyProvider";
import { type SkyActDecl, useSkyActs } from "@/components/sky/useSkyActs";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { SKY_WORK } from "@/components/sky/work";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Reveal } from "@/components/ui/Reveal";
import { formatCount } from "@/lib/format";

const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";

// What the text beside a prompt would say in each state (MOTION.md §9): the sky never carries a
// state by itself. Sample wording for this page only.
const WORK_TEXT: Record<SkyWork, string> = {
  idle: "Nothing is running.",
  sent: "Sent: dust tightens round the prompt bar.",
  streaming: "Streaming: one bright point travels the border.",
  done: "Done: dust releases toward the result.",
  failed: "Failed: dust returns to drift. Nothing flashes.",
};

/** One box the sky can point at: registers with the focus registry and shows when it is the one. */
function Exhibit({ name, children }: { name: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const active = useSkyFocus(ref);
  // The active box's label lights: a motion value drives it, so nothing re-renders.
  const lit = useTransform(active, [0, 1], [0.35, 1]);
  return (
    <div ref={ref} data-testid={`exhibit-${name}`} className="rounded-tile bg-paper-sky p-6 ring-1 ring-line sm:p-8">
      <motion.p style={{ opacity: lit }} className="text-meta text-brand-soft">
        The sky points here
      </motion.p>
      <h3 className="mt-1 font-display text-title font-medium text-ink">{name}</h3>
      <div className="mt-3 text-label text-ink-soft">{children}</div>
      <Button className="mt-5">Focus {name}</Button>
    </div>
  );
}

function Scene({ id, title, children, sectionRef, side }: { id: string; title: string; children: ReactNode; sectionRef: React.RefObject<HTMLElement | null>; side: "left" | "right" }) {
  return (
    <section ref={sectionRef} aria-labelledby={`${id}-h`} data-testid={`scene-${id}`} className={`${WRAP} grid min-h-[92dvh] items-center gap-10 py-24 lg:grid-cols-2`}>
      <div className={side === "left" ? "lg:order-2" : ""}>
        <h2 id={`${id}-h`} className="font-display text-scene font-semibold text-ink">
          {title}
        </h2>
        <p className="sky-text mt-4 max-w-120 text-lead text-ink-soft">Sample copy for the dev page. The photograph behind this section belongs to its act and fades with it.</p>
      </div>
      <Reveal data-testid={`reveal-${id}`}>{children}</Reveal>
    </section>
  );
}

/** A readout of the sky's own numbers, four times a second. A dev page may do that; the sky never does. */
function Readout() {
  const [text, setText] = useState("");
  useEffect(() => {
    const read = () => {
      const sky = window.__glintSky;
      if (!sky) return;
      const { far, mid, near } = sky.lean();
      const stats = sky.stats();
      const state = sky.state();
      // Whole pixels and whole microseconds, through format.ts like every number on screen.
      const px = (v: [number, number]) => `${formatCount(Math.round(v[0]))}, ${formatCount(Math.round(v[1]))}`;
      const micros = (ms: number) => formatCount(Math.round(ms * 1000));
      setText(
        [
          `far   ${px(far)} px`,
          `mid   ${px(mid)} px`,
          `near  ${px(near)} px`,
          `frame ${micros(stats.avgMs)} µs avg, ${micros(stats.maxMs)} µs worst`,
          `mode  ${state.mode} · work ${state.work} · active ${state.active ?? "none"}`,
          `stars ${formatCount(state.drawn)} of ${formatCount(state.stars)} · dust ${formatCount(state.dust)} · level ${state.quality}`,
        ].join("\n"),
      );
    };
    read();
    const timer = window.setInterval(read, 250);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <pre data-testid="sky-readout" aria-label="Sky readout" className="num fixed right-12 bottom-4 z-20 rounded-control bg-well/90 px-3 py-2 text-meta text-ink-soft ring-1 ring-line">
      {text}
    </pre>
  );
}

/** A ring that follows the pointer, so a screen recording shows where the cursor is. `?cursor=1`. */
function CursorMark() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (ref.current) ref.current.style.transform = `translate(${e.clientX - 9}px, ${e.clientY - 9}px)`;
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => window.removeEventListener("pointermove", move);
  }, []);
  return <div ref={ref} aria-hidden className="pointer-events-none fixed top-0 left-0 z-40 size-4.5 rounded-full ring-2 ring-hand" />;
}

export function SkyLab() {
  const params = useSearchParams();
  const declared = params.get("acts") !== "default";
  const header = useRef<HTMLDivElement>(null);
  const screen = useRef<HTMLElement>(null);
  const read = useRef<HTMLElement>(null);
  const pitch = useRef<HTMLElement>(null);
  const close = useRef<HTMLElement>(null);
  const prompt = useRef<HTMLDivElement>(null);
  const result = useRef<HTMLDivElement>(null);
  const sky = useSky();

  // A home-like timeline (MOTION.md §5): Cliffs over the header, a photo per section on alternate
  // sides, the Cliffs again from below at the close. `?acts=default` leaves the page on the default.
  const acts: SkyActDecl[] = declared
    ? [
        { id: "hero", ref: header, kind: "header", photo: "cliffs", strength: PHOTO.home },
        { id: "screen", ref: screen, photo: "orion", side: "left", strength: PHOTO.home },
        { id: "read", ref: read, photo: "lagoon", side: "right", strength: PHOTO.home, turn: -1 },
        { id: "pitch", ref: pitch, photo: "cluster", side: "left", strength: 0.12 },
        { id: "close", ref: close, photo: "cliffs", side: "bottom", strength: 0.1 },
      ]
    : [];
  useSkyActs(acts);

  const target = (state: SkyWork) => (state === "done" ? result : state === "sent" || state === "streaming" ? prompt : undefined);
  const set = (state: SkyWork) => {
    setWorkText(state);
    sky.setWork(state, target(state));
  };
  // `?work=streaming`: a page that is already working when it mounts. This effect runs before the
  // provider's own, so it also shows that a call made before the sky has started is kept.
  const initial = SKY_WORK.find((state) => state === params.get("work")) ?? "idle";
  const [work, setWorkText] = useState<SkyWork>(initial);
  useEffect(() => {
    if (initial !== "idle") sky.setWork(initial, initial === "done" ? result : prompt);
  }, [sky, initial]);

  return (
    <main>
      <div ref={header}>
        <PageHeader photo="home-hero" crumb="Dev page · illustrative, not data" title="The sky" lead="Move the cursor: near, mid and far stars lean by different amounts. Scroll: each depth moves at its own rate, and back again." />
      </div>

      <section aria-labelledby="work-h" className={`${WRAP} py-16`}>
        <h2 id="work-h" className="font-display text-title font-medium text-ink">
          Nebula at work
        </h2>
        <p className="mt-1 text-label text-ink-soft">
          useSky().setWork(state, target). The text always says what the sky shows.{" "}
          <Link href={declared ? "/dev/sky?acts=default" : "/dev/sky"} className="text-brand underline underline-offset-2">
            {declared ? "Default acts" : "Declared acts"}
          </Link>
        </p>
        <div ref={prompt} data-testid="prompt-bar" className="mt-6 flex max-w-180 items-center gap-3 rounded-tile bg-raised-sky px-5 py-4 ring-1 ring-line-strong">
          <span className="text-label text-muted">A prompt bar (sample)</span>
          <span role="status" data-testid="work-text" className="ml-auto text-label text-ink">
            {WORK_TEXT[work]}
          </span>
        </div>
        <div role="group" aria-label="Working state" className="mt-4 flex flex-wrap gap-2">
          {SKY_WORK.map((state) => (
            <Button key={state} onClick={() => set(state)} aria-pressed={work === state}>
              {state}
            </Button>
          ))}
        </div>
        <div ref={result} data-testid="result" className="mt-10 max-w-180 rounded-tile bg-paper-sky p-6 ring-1 ring-line">
          <p className="text-meta text-muted">Illustrative sample</p>
          <p className="mt-1 text-label text-ink-soft">The result lands here. On done, the dust lets go of the prompt bar and comes to this box.</p>
        </div>
      </section>

      <Scene id="screen" title="First exhibit" sectionRef={screen} side="right">
        <Exhibit name="Exhibit one">Hover it, or tab to its button: either makes it the active box. Dust gathers on its edge and its constellation draws.</Exhibit>
      </Scene>
      <Scene id="read" title="Second exhibit" sectionRef={read} side="left">
        <Exhibit name="Exhibit two">With no pointer over a box, the one nearest the centre of the window is active.</Exhibit>
      </Scene>
      <Scene id="pitch" title="Third exhibit" sectionRef={pitch} side="right">
        <Exhibit name="Exhibit three">The rail at the right edge has one star for each exhibit; the current one is lit.</Exhibit>
      </Scene>

      <section ref={close} aria-labelledby="close-h" className={`${WRAP} pt-24 pb-10`}>
        <h2 id="close-h" className="font-display text-title font-medium text-ink">
          The end of the page
        </h2>
        <ul className="mt-6 grid gap-4 sm:grid-cols-3">
          {["One", "Two", "Three"].map((name) => (
            <Reveal as="li" key={name} data-testid={`reveal-last-${name.toLowerCase()}`} className="rounded-tile bg-paper-sky p-5 ring-1 ring-line">
              <p className="text-label text-ink">Card {name.toLowerCase()}</p>
              <p className="mt-1 text-meta text-muted">The last cards reach full opacity at the bottom of the page.</p>
            </Reveal>
          ))}
        </ul>
      </section>

      <Readout />
      {params.get("cursor") === "1" && <CursorMark />}
    </main>
  );
}
