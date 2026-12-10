"use client";

import Link from "next/link";
import { useRef, useSyncExternalStore } from "react";
import { useSkyOpen } from "@/components/sky/useSkyActs";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { PageHeader } from "@/components/ui/PageHeader";
import { Reveal } from "@/components/ui/Reveal";
import { DateText } from "@/components/ui/Type";
import { useMetrics, usePresets, useSavedScreens, useWatchlists } from "@/lib/api/hooks";
import { formatCount, formatDate } from "@/lib/format";
import { recentStore } from "@/lib/recent";
import { countWordCapital } from "./count";

const plural = (n: number, one: string, many: string) => `${formatCount(n)} ${n === 1 ? one : many}`;

type Tile = { href: string; title: string; count: string | null; line: string };

/**
 * The Library's four tiles (the mock canvas's Library artboard): a count, a title and one line.
 * Every count is the API's; a tile shows none until its count is known.
 */
function useTiles(): Tile[] {
  const screens = useSavedScreens();
  const lists = useWatchlists();
  const presets = usePresets();
  const metrics = useMetrics();
  const presetCount = presets.data?.presets.length;
  return [
    {
      href: "/saved",
      title: "Saved screens",
      count: screens.data && lists.data ? `${plural(screens.data.screens.length, "screen", "screens")}, ${plural(lists.data.watchlists.length, "watchlist", "watchlists")}` : null,
      line: "Your screens and watchlists, with what changed since the last build.",
    },
    {
      href: "/presets",
      title: "Presets",
      count: presetCount === undefined ? null : plural(presetCount, "preset", "presets"),
      line: `${presetCount === undefined ? "Starting points" : `${countWordCapital(presetCount)} starting ${presetCount === 1 ? "point" : "points"}`} from published strategies, each with what it misses.`,
    },
    {
      href: "/metrics",
      title: "Metrics",
      count: metrics.data ? plural(metrics.data.metrics.length, "metric", "metrics") : null,
      line: "Every figure Glint computes, with its formula, inputs and where it misleads.",
    },
    { href: "/about", title: "How Glint works", count: "Methodology", line: "Where the numbers come from, what is left out, and why." },
  ];
}

/**
 * The Library (the mock canvas's Library artboard): four plain cards, each saying how much is
 * behind it, and what was opened lately in this browser.
 */
export function LibraryPage() {
  const tiles = useTiles();
  const recent = useSyncExternalStore(recentStore.subscribe, recentStore.get, recentStore.server);
  useSkyOpen(); // the tiles are cards and the list below carries no figures, only names and dates
  // The four tiles are the page's primary card: the one box the sky points at (MOTION.md §4). No rail outside Home.
  const grid = useRef<HTMLUListElement>(null);
  useSkyFocus(grid, { rail: false });
  return (
    <main>
      <PageHeader photo="library" title="Library" lead="Saved work, starting screens, metric definitions and methods." />
      <div className="mx-auto w-full max-w-290 space-y-10 px-4 pb-16 sm:px-10">
        <ul ref={grid} aria-label="Library" className="grid gap-6 sm:grid-cols-2">
          {tiles.map((t) => (
            <Reveal as="li" key={t.href}>
              <Link
                href={t.href}
                className="flex min-h-44 flex-col justify-end gap-2 rounded-sheet bg-paper-sky p-7 shadow-card ring-1 ring-line transition-shadow duration-150 ease-out hover:ring-line-strong"
              >
                <p className="min-h-4 text-meta text-brand">{t.count}</p>
                <h2 className="font-display text-headline font-medium text-ink">{t.title}</h2>
                <p className="text-prose text-ink-soft">{t.line}</p>
              </Link>
            </Reveal>
          ))}
        </ul>
        <section aria-labelledby="library-recent-h">
          <h2 id="library-recent-h" className="font-display text-headline font-medium text-ink">
            Recently opened
          </h2>
          {recent.length === 0 ? (
            <p className="mt-2 text-label text-ink-soft">Nothing yet. Saved screens, watchlists, presets and metrics you open in this browser are listed here.</p>
          ) : (
            <ul aria-label="Recently opened" className="mt-3 divide-y divide-line border-t border-line">
              {recent.map((r) => (
                <li key={r.href}>
                  <Link href={r.href} className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 py-3 hover:bg-dune/40">
                    <span className="min-w-0 flex-1 text-ink">{r.label}</span>
                    <span className="w-32 text-prose text-ink-soft sm:w-40">{r.kind}</span>
                    <DateText iso={r.at} className="w-24 text-right text-meta text-muted">
                      {formatDate(r.at)}
                    </DateText>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
