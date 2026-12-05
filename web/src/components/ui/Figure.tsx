"use client";

import dynamic from "next/dynamic";
import type { ComponentType } from "react";

/**
 * Small isometric line figures (@lucasmarkes/hairline) for Home's feature sections and the empty
 * and loading states. Decoration beside words that already say everything, so they are
 * `aria-hidden`.
 * - Colour comes from the theme's tokens (the `.hairline` rule in globals.css), never the
 *   library's own palette.
 * - Each figure loads on its own (`next/dynamic`), so a page pays only when it shows one. Until it
 *   draws (and with scripting off) the box keeps its 5:4 shape, so nothing shifts.
 * - Under reduced motion a figure doesn't answer the pointer, and a playing one rests (the library
 *   does that part).
 */

type HairlineProps = { intensity?: number; play?: boolean; theme?: "auto" | "light" | "dark"; className?: string };

const box = () => <div className="aspect-[5/4] w-full" />;
const load = (pick: (m: typeof import("@lucasmarkes/hairline/react")) => ComponentType<HairlineProps>) =>
  dynamic(() => import("@lucasmarkes/hairline/react").then(pick), { ssr: false, loading: box });

// One figure per feature, chosen for what the feature does (the README's descriptions in brackets).
const FIGURES = {
  /** The screener (three test sieves stacked over a pan). */
  sieve: load((m) => m.Sieve),
  /** Research (a stand loupe on a ruled sheet). */
  loupe: load((m) => m.Loupe),
  /** Presets (a cabinet of drawers, one sliding out). */
  drawer: load((m) => m.Drawer),
  /** The metric dictionary (crooked lines a formatter snaps square). */
  format: load((m) => m.Format),
  /** About (a question mark of a bent bar and a ball). */
  query: load((m) => m.Query),
  /** Calls (a phone in layers). */
  phone: load((m) => m.Phone),
  /** Pitches (a laptop, its lid on a spring). */
  laptop: load((m) => m.Laptop),
  /** One pitch (an app window in layers). */
  exploded: load((m) => m.Exploded),
  /** The paper fund (a vault door with a dial). */
  vault: load((m) => m.Vault),
  /** The agent room (a hub with tiles on links). */
  hub: load((m) => m.Hub),
  /** One debate (a path that lights hop by hop). */
  relay: load((m) => m.Relay),
  /** Saved screens (a bank of lockers, one ajar). */
  lockers: load((m) => m.Lockers),
  /** Settings (a patch panel of ports and cables). */
  patch: load((m) => m.Patch),
  /** Nothing here yet (a wire basket showing its bare floor). */
  basket: load((m) => m.Basket),
  /** Loading (crates riding a belt through a gate; plays). */
  slow: load((m) => m.Slow),
} satisfies Record<string, ComponentType<HairlineProps>>;

export type FigureName = keyof typeof FIGURES;

export function Figure({
  name,
  on = "paper",
  play = false,
  className = "",
}: {
  name: FigureName;
  /** The surface the figure sits on: its plates are filled with it. */
  on?: "paper" | "ground";
  /** Walk through its answer on its own (loading). Rests under reduced motion. */
  play?: boolean;
  /** Its width (the height follows at 5:4), and placement. */
  className?: string;
}) {
  const F = FIGURES[name];
  return (
    <div aria-hidden data-on={on} className={`hairline shrink-0 motion-reduce:pointer-events-none ${className}`}>
      <F intensity={0.5} play={play} />
    </div>
  );
}
