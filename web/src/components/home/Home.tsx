"use client";

import { motion, type MotionValue, motionValue, useTransform } from "motion/react";
import Link from "next/link";
import { type ReactNode, type RefObject, useRef } from "react";
import { PHOTO } from "@/components/sky/acts";
import { useSkyStill } from "@/components/sky/SkyProvider";
import { useSkyActProgress, useSkyActs } from "@/components/sky/useSkyActs";
import { Backdrop } from "@/components/ui/Backdrop";
import { Exhibit, ExhibitGroup } from "@/components/ui/Exhibit";
import { Icon } from "@/components/ui/Icon";
import { useReducedMotion } from "@/components/ui/motion";
import { Provenance } from "@/components/ui/Provenance";
import { Reveal } from "@/components/ui/Reveal";
import { DateText } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useDebates, useMeta, useMetrics, usePitches } from "@/lib/api/hooks";
import { formatCount, formatDateEt } from "@/lib/format";
import { AMBIENT, CURVE, DURATION } from "@/lib/motion/tokens";
import { AskBar } from "./AskBar";
import { Count } from "./Count";
import { DebateSample, PitchSample, ReportSample, ScreenSample } from "./Samples";
import { SAMPLE } from "./sample";

// Home (WT-59, docs/design/DUNE.md §1, MOTION.md §5 and §7): a prompt. You ask Nebula; the bar
// opens the page that does the work. Below it, four exhibits show real work, frozen and labelled,
// and grow under the cursor. Three figures come from the current build. Nothing on this page
// calls a model, on load or on send.

/** Without a sky (a unit render, a still sky) the proof is simply counted. */
const FULL = motionValue(1);

/**
 * An act's progress, or null when it will not move: no sky, or a still sky (reduced motion, or a
 * device that draws in software, MOTION.md §11). Then titles are lit and figures counted.
 */
function useActProgress(id: string): MotionValue<number> | null {
  const progress = useSkyActProgress(id);
  return useSkyStill() ? null : progress;
}

const WRAP = "mx-auto w-full max-w-290 px-4 sm:px-10";
const LINK = "inline-flex items-center gap-1.5 self-start text-section font-semibold text-brand-soft underline-offset-4 transition-colors duration-(--dur-fast) hover:text-ink hover:underline";

// The hero's first load (MOTION.md §2 `scene`): the headline's words arrive 160 ms apart, then the
// lead and the bar. CSS, so it runs before the page hydrates; the text is in the HTML throughout.
// Every value comes from lib/motion/tokens.ts.
const WORD_DELAY = DURATION.base;
const AFTER_WORDS = WORD_DELAY + 3 * AMBIENT.sceneWordGap + DURATION.fast;
const HERO_CSS = `
@keyframes home-rise { from { opacity: 0; transform: translateY(0.4em); } }
.home-word { display: inline-block; animation: home-rise ${DURATION.scene}ms cubic-bezier(${CURVE.enter.join(",")}) both; animation-delay: calc(${WORD_DELAY}ms + var(--i) * ${AMBIENT.sceneWordGap}ms); }
.home-in { animation: home-rise ${DURATION.scene}ms cubic-bezier(${CURVE.enter.join(",")}) both; animation-delay: calc(${AFTER_WORDS}ms + var(--i, 0) * ${DURATION.instant}ms); }
@media (prefers-reduced-motion: reduce) { .home-word, .home-in { animation: none; } }
html[data-motion="reduce"] .home-word, html[data-motion="reduce"] .home-in { animation: none; }
`;

function Words({ text, className = "" }: { text: string; className?: string }) {
  return (
    <span className={className}>
      {text.split(" ").map((w, i, all) => (
        <span key={i}>
          <span className="home-word" style={{ "--i": i } as React.CSSProperties}>
            {w}
          </span>
          {i < all.length - 1 ? " " : null}
        </span>
      ))}
    </span>
  );
}

/** The lead's figure: the companies in the current build, from /api/meta. Never typed in. */
function Lead() {
  const meta = useMeta();
  const n = meta.data?.universe_counts?.companies ?? null;
  // Until the build answers, the sentence keeps its room but isn't shown, so the figure arriving
  // moves nothing. With no count (no build, or the API down) it says "the" SEC filers: no figure.
  const settled = !meta.isPending;
  return (
    <p className={`sky-text home-in max-w-175 text-lead text-ink-soft sm:text-lead-home ${settled ? "" : "invisible"}`} style={{ "--i": 0 } as React.CSSProperties}>
      Nebula screens{" "}
      {n != null ? <span className="num text-ink">{formatCount(n)}</span> : settled ? "the" : <span className="num">0,000</span>}{" "}
      SEC filers, writes the research and builds the pitch. Every figure links to its source.
    </p>
  );
}

function Hero({ bandRef }: { bandRef: RefObject<HTMLDivElement | null> }) {
  return (
    <div ref={bandRef}>
      <Backdrop photo="home-hero" shade="header" priority drift className="-mt-shell">
        <div aria-hidden className="h-shell bg-linear-to-b/oklab from-ground/80 to-transparent" />
        <header className={`${WRAP} flex flex-col items-center gap-7 pt-16 pb-28 text-center sm:pt-24 sm:pb-40`}>
          <p className="sky-text home-in flex items-center gap-2.5 text-section text-brand-soft sm:text-[1.125rem]" style={{ "--i": -6 } as React.CSSProperties}>
            <Icon name="spark" className="fill-current text-[0.875rem]" />
            Nebula, Glint&apos;s own Agentic Hedge Fund
          </p>
          <h1 className="sky-text font-display text-hero font-semibold text-ink">
            <Words text="Your own Analyst" />
          </h1>
          <Lead />
          <div className="home-in mt-2 w-full max-w-215" style={{ "--i": 2 } as React.CSSProperties}>
            <AskBar id="ask" shortcut />
          </div>
        </header>
      </Backdrop>
    </div>
  );
}

/** A scene title that lights word by word as its act runs (MOTION.md §5: 12% of progress apart). */
function SceneTitle({ id, text, act }: { id: string; text: string; act: string }) {
  const progress = useActProgress(act);
  const reduced = useReducedMotion();
  const words = text.split(" ");
  return (
    <h2 id={id} className="sky-text font-display text-scene font-semibold text-ink">
      {words.map((w, i) => (
        <span key={i}>
          {progress && !reduced ? <LitWord progress={progress} i={i} word={w} /> : w}
          {i < words.length - 1 ? " " : null}
        </span>
      ))}
    </h2>
  );
}

/** An unlit word is dimmed, never faint: large text keeps at least 3:1 against the ground (axe, a11y.spec). */
const UNLIT = 0.6;

function LitWord({ progress, i, word }: { progress: MotionValue<number>; i: number; word: string }) {
  // Dim until the act reaches this word, lit 20% of the act later; scrolling back dims it again.
  const start = 0.1 + i * 0.12;
  const opacity = useTransform(progress, [start, start + 0.2], [UNLIT, 1], { clamp: true });
  const y = useTransform(progress, [start, start + 0.2], ["0.3em", "0em"], { clamp: true });
  return (
    <motion.span style={{ opacity, y }} className="inline-block">
      {word}
    </motion.span>
  );
}

function Scene({
  id,
  sectionRef,
  you,
  title,
  body,
  link,
  flip,
  children,
}: {
  id: string;
  sectionRef: RefObject<HTMLElement | null>;
  you: string;
  title: string;
  body: ReactNode;
  link: { href: string; text: string };
  /** The exhibit on the left. */
  flip?: boolean;
  children: ReactNode;
}) {
  return (
    <section ref={sectionRef} id={id} aria-labelledby={`${id}-h`} data-testid={`scene-${id}`} className={`${WRAP} grid items-center gap-10 py-20 sm:py-28 lg:min-h-[88dvh] lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16`}>
      <div className={`flex flex-col gap-5 ${flip ? "lg:order-2" : ""}`}>
        <p className="inline-flex items-baseline gap-2.5 self-start rounded-[14px_14px_14px_4px] bg-paper-sky px-3.5 py-2 text-label text-ink ring-1 ring-line">
          <span className="text-meta text-muted">You</span>
          {you}
        </p>
        <SceneTitle id={`${id}-h`} text={title} act={id} />
        <p className="sky-text max-w-120 text-prose text-ink-soft sm:text-scene-body">{body}</p>
        <Link href={link.href} className={LINK}>
          {link.text}
        </Link>
      </div>
      <Reveal className={flip ? "lg:order-1" : ""}>{children}</Reveal>
    </section>
  );
}

/** The three figures from the current build; they count up once as the proof act runs, then hold. */
function Proof({ sectionRef }: { sectionRef: RefObject<HTMLElement | null> }) {
  const meta = useMeta();
  const metrics = useMetrics();
  const act = useActProgress("proof");
  const progress = useTransform(act ?? FULL, [0.15, 0.45], [0, 1], { clamp: true });
  const m = meta.data;
  const companies = m?.universe_counts?.companies ?? null;
  const count = metrics.data?.metrics.length ?? null;
  const filings = m?.as_of.fundamentals ?? null;
  const NO_BUILD = "No build yet: run glint refresh.";
  /** The figure; while it loads a placeholder; once answered without it, "—" and why. */
  const figure = (value: ReactNode | null, q: { isPending: boolean; error: unknown }, why: string) => {
    if (value != null) return value;
    if (q.isPending) return <span aria-hidden className="inline-block h-[0.8em] w-[3ch] rounded-control bg-line" />;
    const reason = q.error instanceof ApiError && q.error.kind === "no_build" ? NO_BUILD : q.error ? "The build's details didn't load." : why;
    return (
      <span title={reason}>
        —<span className="sr-only"> ({reason})</span>
      </span>
    );
  };
  const items: { key: string; value: ReactNode; label: string }[] = [
    {
      key: "companies",
      value: figure(companies != null ? <Count value={companies} format={(v) => formatCount(Math.round(v))} progress={progress} /> : null, meta, NO_BUILD),
      label: "SEC filers in this build",
    },
    { key: "metrics", value: figure(count != null ? <Count value={count} format={(v) => formatCount(Math.round(v))} progress={progress} /> : null, metrics, NO_BUILD), label: "metrics, each with its formula" },
    { key: "filings", value: figure(filings ? <DateText iso={filings}>{formatDateEt(filings)}</DateText> : null, meta, NO_BUILD), label: "filings read up to" },
  ];
  return (
    <section ref={sectionRef} aria-labelledby="proof-h" className={`${WRAP} py-20 sm:py-28`}>
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="proof-h" className="sky-text font-display text-headline font-semibold text-ink">
          From the current build
        </h2>
        <Provenance kind="real" detail={m?.build_id ? <>build {m.build_id}</> : "read from the build"} className="sky-text text-ink-soft" />
      </div>
      <ul aria-label="From this build" className="mt-8 grid gap-4 sm:grid-cols-3">
        {items.map((f) => (
          <Reveal as="li" key={f.key} data-testid={`proof-${f.key}`} className="rounded-tile bg-paper-sky p-6 ring-1 ring-line sm:p-7">
            <p className="num font-display text-stat font-semibold text-ink">{f.value}</p>
            <p className="mt-2 text-label text-ink-soft">{f.label}</p>
          </Reveal>
        ))}
      </ul>
    </section>
  );
}


const RULES: [string, string][] = [
  ["Models write. Code computes.", "No model supplies a number. Each one comes from a filing, a price or a calculation."],
  ["Limits are code.", "Position limits are checked when a trade is proposed and again when it is decided."],
  ["Nothing is overwritten.", "Every decision is logged with its inputs. A correction is a new entry."],
];

function Rules() {
  return (
    <section aria-labelledby="rules-h" className={`${WRAP} pb-20`}>
      <h2 id="rules-h" className="sr-only">
        Rules Glint keeps
      </h2>
      <ul className="grid gap-x-10 gap-y-8 border-t border-line pt-10 md:grid-cols-3">
        {RULES.map(([t, b]) => (
          <li key={t}>
            <p className="sky-text font-display text-title font-semibold text-ink">{t}</p>
            <p className="sky-text mt-2 max-w-80 text-prose text-ink-soft">{b}</p>
          </li>
        ))}
      </ul>
      <p className="sky-text mt-8 text-label text-muted">Paper money only. Nothing in Glint can move real money.</p>
    </section>
  );
}

function Models() {
  return (
    <section aria-labelledby="models-h" className={`${WRAP} pb-24`}>
      <h2 id="models-h" className="sr-only">
        Nebula and Spark
      </h2>
      <div className="grid gap-px overflow-hidden rounded-tile bg-line ring-1 ring-line sm:grid-cols-2">
        <div className="bg-raised-sky p-6 sm:p-8">
          <p className="flex items-center gap-2.5 font-display text-title font-semibold text-ink">
            <Icon name="spark" className="fill-current text-[1rem] text-brand" />
            Nebula
          </p>
          <p className="mt-2 text-prose text-ink-soft">The thorough one. Research reports, pitches and the three-agent debate.</p>
        </div>
        <div className="bg-raised-sky p-6 sm:p-8">
          <p className="flex items-center gap-2.5 font-display text-title font-semibold text-ink">
            <Icon name="spark" className="text-[1rem] text-brand-soft" />
            Spark
          </p>
          <p className="mt-2 text-prose text-ink-soft">The fast one, for quick jobs. Turning a sentence into a screen is next; until then the bar opens the screener and says what it left out.</p>
        </div>
      </div>
    </section>
  );
}

export function Home() {
  const hero = useRef<HTMLDivElement>(null);
  const screen = useRef<HTMLElement>(null);
  const read = useRef<HTMLElement>(null);
  const pitch = useRef<HTMLElement>(null);
  const debate = useRef<HTMLElement>(null);
  const proof = useRef<HTMLElement>(null);
  const close = useRef<HTMLElement>(null);

  // MOTION.md §5's acts. Each exhibit has its photograph on its own side; the pitch's drops to
  // 0.12 so the slide is the brightest thing on screen; the proof is stars only; the Cliffs come
  // back from below at the close. Declaring acts opens the body to the sky: every figure below
  // sits on a card or a well (e2e/sky.spec.ts checks).
  useSkyActs([
    { id: "hero", ref: hero, kind: "header", photo: "cliffs", strength: PHOTO.home },
    { id: "screen", ref: screen, photo: "orion", side: "right", strength: PHOTO.home },
    { id: "read", ref: read, photo: "lagoon", side: "left", strength: PHOTO.home, turn: -1 },
    { id: "pitch", ref: pitch, photo: "cluster", side: "right", strength: 0.12 },
    { id: "debate", ref: debate, photo: "orion", side: "left", strength: PHOTO.home, mirror: true, turn: -1 },
    { id: "proof", ref: proof, photo: null },
    { id: "close", ref: close, photo: "cliffs", side: "bottom", strength: 0.1 },
  ]);

  const t = SAMPLE.company.ticker;
  const name = SAMPLE.company.name;
  // The sample's pitch and debate were frozen from one install's database: they open where they
  // are stored, and anywhere else (mock mode, another install) the pitches and the room open.
  const pitches = usePitches();
  const debates = useDebates();
  const pitchStored = pitches.data?.pitches.some((p) => p.id === SAMPLE.pitch.id) ?? false;
  const debateStored = debates.data?.debates.some((d) => d.id === SAMPLE.debate.id) ?? false;
  return (
    <main>
      <style href="home-hero" precedence="default">
        {HERO_CSS}
      </style>
      <Hero bandRef={hero} />

      <ExhibitGroup>
        <Scene
          id="screen"
          sectionRef={screen}
          you="Find quality compounders"
          title="Screen the market."
          body={
            <>
              Every company through the preset&apos;s filters, one at a time. See who passed, who failed and who had no data to test.
            </>
          }
          link={{ href: `/screener?preset=${SAMPLE.screen.preset_id}`, text: "Open the screener" }}
        >
          <Exhibit href={`/screener?preset=${SAMPLE.screen.preset_id}`} label={`Open the screener with ${SAMPLE.screen.name}`} testId="exhibit-screen">
            <ScreenSample />
          </Exhibit>
        </Scene>
        <Scene
          id="read"
          sectionRef={read}
          flip
          you={`What protects ${name}'s margin?`}
          title="Read with sources."
          body="The business, the numbers, the valuation and the risks. Every figure opens the filing it came from."
          link={{ href: `/research/${t}`, text: "Read the report" }}
        >
          <Exhibit href={`/research/${t}`} label={`Open ${SAMPLE.company.name}'s research report`} testId="exhibit-read">
            <ReportSample />
          </Exhibit>
        </Scene>
        <Scene
          id="pitch"
          sectionRef={pitch}
          you={`Pitch ${name} ${SAMPLE.pitch.direction}`}
          title="Build the pitch."
          body="Thesis, peers, valuation and risks, on slides, each figure the report's. Export to PowerPoint."
          link={{ href: "/pitches", text: "Open the pitches" }}
        >
          <Exhibit
            href={pitchStored ? `/pitches/${SAMPLE.pitch.id}` : "/pitches"}
            label={pitchStored ? `Open the ${SAMPLE.pitch.direction} pitch for ${name}` : "Open the stored pitches"}
            testId="exhibit-pitch"
          >
            <PitchSample />
          </Exhibit>
        </Scene>
        <Scene
          id="debate"
          sectionRef={debate}
          flip
          you={`Should the fund buy ${name}?`}
          title="Argue the trade."
          body="An analyst proposes. A risk manager pushes back. A portfolio manager sizes it. Code checks the mandate between turns, and you approve or reject."
          link={{ href: `/fund/room?ticker=${t}&action=buy`, text: "Open the agent room" }}
        >
          <Exhibit
            href={debateStored ? `/fund/room/${SAMPLE.debate.id}` : "/fund/room"}
            label={debateStored ? `Open the recorded debate on ${name}` : "Open the recorded debates"}
            testId="exhibit-debate"
          >
            <DebateSample />
          </Exhibit>
        </Scene>
      </ExhibitGroup>

      <Proof sectionRef={proof} />
      <Rules />
      <Models />

      <section ref={close} aria-labelledby="close-h" className={`${WRAP} flex flex-col items-center gap-8 pt-12 pb-32 text-center`}>
        <h2 id="close-h" className="sky-text font-display text-display font-semibold text-ink">
          Start with a question.
        </h2>
        <AskBar id="ask-close" className="w-full max-w-215" />
      </section>
    </main>
  );
}
