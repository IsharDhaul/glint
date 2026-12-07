"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { LIBRARY_DOORS } from "@/components/layout/nav";
import { Backdrop } from "@/components/ui/Backdrop";
import { PageHeader } from "@/components/ui/PageHeader";
import { DateText } from "@/components/ui/Type";
import { useMetrics, usePresets, useSavedScreens, useWatchlists } from "@/lib/api/hooks";
import { formatCount, formatDate } from "@/lib/format";
import { recentStore } from "@/lib/recent";

const plural = (n: number, one: string, many: string) => `${formatCount(n)} ${n === 1 ? one : many}`;

/** What is behind each door, counted from the API. Empty until the count is known. */
function useDoorCounts(): Record<string, string | null> {
  const screens = useSavedScreens();
  const lists = useWatchlists();
  const presets = usePresets();
  const metrics = useMetrics();
  return {
    "/saved": screens.data && lists.data ? `${plural(screens.data.screens.length, "screen", "screens")}, ${plural(lists.data.watchlists.length, "watchlist", "watchlists")}` : null,
    "/presets": presets.data ? plural(presets.data.presets.length, "preset", "presets") : null,
    "/metrics": metrics.data ? plural(metrics.data.metrics.length, "metric", "metrics") : null,
    "/about": "Methodology",
  };
}

/**
 * The Library (HANDOFF.md §5): four photo doors, each saying how much is behind it, and what
 * was opened lately in this browser.
 */
export function LibraryPage() {
  const counts = useDoorCounts();
  const recent = useSyncExternalStore(recentStore.subscribe, recentStore.get, recentStore.server);
  return (
    <main>
      <PageHeader photo="library-old-growth" title="Library" lead="Your saved work, and the reference pages behind every number Glint shows." />
      <div className="mx-auto w-full max-w-290 space-y-10 px-4 pb-16 sm:px-10">
        <ul aria-label="Library" className="grid gap-5 sm:grid-cols-2">
          {LIBRARY_DOORS.map((d) => (
            <li key={d.href}>
              <Link href={d.href} className="group block rounded-tile">
                <Backdrop photo={d.photo} shade="side" sizes="(min-width: 40rem) 50vw, 100vw" className="rounded-tile ring-1 ring-line transition-shadow duration-150 ease-out group-hover:ring-line-strong">
                  <div className="flex min-h-56 max-w-96 flex-col justify-end p-7">
                    <p className="min-h-4 text-meta text-brand">{counts[d.href]}</p>
                    <h2 className="mt-1 font-display text-headline font-medium text-ink">{d.label}</h2>
                    <p className="mt-2 text-label text-ink">{d.what}</p>
                  </div>
                </Backdrop>
              </Link>
            </li>
          ))}
        </ul>
        <section aria-labelledby="library-recent-h">
          <h2 id="library-recent-h" className="font-display text-title font-medium text-ink">
            Recently opened
          </h2>
          {recent.length === 0 ? (
            <p className="mt-2 text-label text-ink-soft">Nothing yet. Saved screens, watchlists, presets and metrics you open in this browser are listed here.</p>
          ) : (
            <ul aria-label="Recently opened" className="mt-2 divide-y divide-line border-y border-line">
              {recent.map((r) => (
                <li key={r.href}>
                  <Link href={r.href} className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5 py-3 hover:bg-dune/40">
                    <span className="min-w-0 flex-1 text-ink">{r.label}</span>
                    <span className="w-32 text-label text-ink-soft">{r.kind}</span>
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
