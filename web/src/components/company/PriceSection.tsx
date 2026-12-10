"use client";

import Link from "next/link";
import { useCallback, useMemo, useRef, useState } from "react";
import type { PriceSeries } from "@/components/charts/PriceChart";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { Provenance } from "@/components/ui/Provenance";
import { Reveal } from "@/components/ui/Reveal";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useHistory, usePrices } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount, formatDate, formatMetric } from "@/lib/format";
import { PANES, paneSeries, readingAt, stepStops, type Reading } from "@/lib/panes";
import { type PaneData, PricePanes } from "./PricePanes";

type S = components["schemas"];
type Def = S["MetricDefinition"];

const BASIS_WORDS = { ttm: "trailing twelve months", fy: "fiscal year" } as const;
const PANE_COLOR = ["chart-c", "chart-a", "chart-b", "chart-c"] as const;
const EMPTY_NOTE = "no history in this build";

/**
 * Daily closes against SPY, as % change from the first close shown, with revenue, operating
 * margin, ROIC and P/E under it on the same crosshair (HANDOFF.md §5, screener detail). Prices are
 * tier 2 and say so. The chart draws only the build's bars and the build's metric history: with no
 * bars for the company there is no chart, and the section says why. Under the chart, each pane's
 * value at the crosshair's date, at its period end and with its source; a missing one is "—" with
 * its reason.
 */
export function PriceSection({ ticker, current, defs }: { ticker: string; current: S["CompanyResponse"]["metrics"]; defs: ReadonlyMap<string, Def> }) {
  const own = usePrices(ticker);
  const spy = usePrices("SPY");
  // Four fixed queries, in the order of PANES (a constant), so the hook order never changes.
  const history = [useHistory(ticker, PANES[0]!.metric), useHistory(ticker, PANES[1]!.metric), useHistory(ticker, PANES[2]!.metric), useHistory(ticker, PANES[3]!.metric)];
  const [at, setAt] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");

  const series = useMemo<PriceSeries[]>(() => {
    if (!own.data) return [];
    const out: PriceSeries[] = [{ id: ticker, label: ticker, points: own.data.bars.map((b) => ({ time: b.date, value: b.close })) }];
    if (spy.data) out.push({ id: "SPY", label: "SPY", color: "chart-b", points: spy.data.bars.map((b) => ({ time: b.date, value: b.close })) });
    return out;
  }, [own.data, spy.data, ticker]);

  const [h0, h1, h2, h3] = history.map((h) => h.data?.points);
  const loaded = history.every((h) => h.data !== undefined || h.error !== null);
  const pane = useMemo(() => [h0, h1, h2, h3].map((points, i) => paneSeries(PANES[i]!.metric, points ?? [])), [h0, h1, h2, h3]);
  const name = useCallback((metric: string) => defs.get(metric)?.name ?? metric.replaceAll("_", " "), [defs]);
  const fmt = useCallback(
    (metric: string) => (v: number) => {
      const d = defs.get(metric);
      return d ? formatMetric(d, v) : String(v);
    },
    [defs],
  );
  const from = own.data?.bars[0]?.date;
  const data = useMemo<PaneData[]>(
    () =>
      PANES.map((p, i) => ({
        id: p.metric,
        label: name(p.metric),
        color: PANE_COLOR[i]!,
        // Drawn inside the price window only (the time axis has a slot per date any series has, so
        // older history would be squeezed against the edge); the readout and the table use all of it.
        points: pane[i]!.points.filter((x): x is { time: string; value: number } => x.value !== null && (from === undefined || x.time >= from)),
        format: fmt(p.metric),
        emptyNote: EMPTY_NOTE,
      })),
    [pane, name, fmt, from],
  );
  const bars = own.data?.bars;
  const stops = useMemo(() => stepStops(pane, bars?.[0]?.date, bars?.at(-1)?.date), [pane, bars]);

  const readings: Reading[] = PANES.map((p, i) => {
    const cur = current[p.metric];
    return readingAt(pane[i]!, at, name(p.metric), cur?.value === null || cur?.value === undefined ? (cur?.note?.message ?? null) : null);
  });
  const missing = own.error instanceof ApiError && own.error.status === 404;
  const box = useRef<HTMLDivElement>(null);
  useSkyFocus(box, { rail: false }); // no rail outside Home

  const move = (date: string | null, via: "pointer" | "key") => {
    setAt(date);
    if (via !== "key") return;
    const rs = PANES.map((p, i) => {
      const r = readingAt(pane[i]!, date, name(p.metric), null);
      return `${name(p.metric)} ${r.state === "value" ? `${fmt(p.metric)(r.value)} for the period ended ${r.periodEnd}` : "none"}`;
    });
    setAnnounce(date ? `${formatDate(date)}: ${rs.join("; ")}` : "Showing the latest period");
  };

  return (
    // The card rises as it enters (MOTION.md §5) and is the page's primary card: the one box the sky points at.
    <Reveal as="section" aria-label="Price" className="relative hover:z-1 focus-within:z-1">
    <div ref={box} className="space-y-3 rounded-panel border border-line bg-paper p-5 shadow-card">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="font-display text-title font-medium text-ink">Price against SPY</h2>
        <Provenance kind="real" detail="daily closes from the build, a labelled second tier" />
      </div>
      {own.error ? (
        missing ? (
          <p className="text-label text-ink-soft">This build has no daily prices for {ticker}, so there is no chart. Fundamentals above don&apos;t depend on prices.</p>
        ) : (
          <ErrorState source="Prices" detail="Everything else on this page is unaffected." onRetry={() => void own.refetch()} />
        )
      ) : !own.data || !loaded ? (
        <Skeleton shape="block" className="h-64" />
      ) : (
        <>
          <PricePanes label={`${ticker} daily closes${series.length > 1 ? " against SPY, as % change from the first close shown" : ""}, with revenue, operating margin, ROIC and P/E at their period ends`} price={series} panes={data} stops={stops} at={at} onAt={move} />
          <p role="status" className="sr-only">
            {announce}
          </p>
          <div data-testid="pane-readout" className="space-y-2">
            <p className="text-label text-ink">
              {at ? (
                <>
                  Fundamentals as of <DateText iso={at}>{formatDate(at)}</DateText>
                </>
              ) : (
                "Latest fundamentals"
              )}
              <span className="text-muted"> · each at the end of its period, never ahead of it</span>
            </p>
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">
              {PANES.map((p, i) => {
                const r = readings[i]!;
                return (
                  <div key={p.metric} data-pane={p.metric} className="min-w-0 space-y-0.5">
                    <dt className="text-meta text-muted">{name(p.metric)}</dt>
                    {r.state === "value" ? (
                      <>
                        <dd data-testid={`pane-${p.metric}`} className="num text-figure-xl font-semibold text-ink">
                          {fmt(p.metric)(r.value)}
                        </dd>
                        <dd className="text-meta text-muted">
                          {BASIS_WORDS[r.basis]} to <DateText iso={r.periodEnd}>{formatDate(r.periodEnd)}</DateText>.{" "}
                          <Link href={`/metrics#${p.metric}`} className="text-brand underline underline-offset-2">
                            Glint metric <Id>{p.metric}</Id>
                          </Link>
                          , from the filings under Sources.
                        </dd>
                      </>
                    ) : (
                      <>
                        <dd data-testid={`pane-${p.metric}`} className="num text-figure-xl font-semibold text-muted" aria-label="missing">
                          —
                        </dd>
                        <dd className="text-meta text-muted">{r.reason}</dd>
                      </>
                    )}
                  </div>
                );
              })}
            </dl>
          </div>
          <details className="text-label">
            <summary className="cursor-pointer text-ink-soft">The same figures as a table</summary>
            <PaneTable pane={pane} name={name} fmt={fmt} />
          </details>
          <p className="text-meta text-muted">
            {formatCount(own.data.bars.length)} sessions to <DateText iso={own.data.as_of}>{formatDate(own.data.as_of)}</DateText>. {own.data.adjusted ? "Closes are adjusted for splits." : "Closes are unadjusted."} Both lines are % change from
            the first close shown, price only (no dividends).{spy.error ? " SPY didn't load, so only the company is drawn." : ""} The panes plot each figure at the end of its period, not the day it was filed, so a point can sit weeks before the
            public could have seen it. Hover or press the left and right arrow keys on the chart to read a date.
          </p>
        </>
      )}
    </div>
    </Reveal>
  );
}

function PaneTable({ pane, name, fmt }: { pane: ReturnType<typeof paneSeries>[]; name: (m: string) => string; fmt: (m: string) => (v: number) => string }) {
  const dates = [...new Set(pane.flatMap((p) => p.points.map((x) => x.time)))].sort().reverse();
  if (dates.length === 0) return <p className="mt-2 text-meta text-muted">This build keeps no history of these figures for this company.</p>;
  return (
    <table className="mt-2 w-full text-meta">
      <caption className="sr-only">Revenue, operating margin, ROIC and P/E at each period end the build keeps</caption>
      <thead>
        <tr className="border-b border-line text-left text-muted">
          <th scope="col" className="py-1 pr-2 font-normal">
            Period end
          </th>
          {PANES.map((p) => (
            <th key={p.metric} scope="col" className="py-1 pr-2 text-right font-normal">
              {name(p.metric)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {dates.map((d) => (
          <tr key={d} className="border-b border-line">
            <th scope="row" className="py-1 pr-2 text-left font-normal text-ink-soft">
              <DateText iso={d}>{formatDate(d)}</DateText>
            </th>
            {PANES.map((p, i) => {
              const hit = pane[i]!.points.find((x) => x.time === d);
              return (
                <td key={p.metric} className="num py-1 pr-2 text-right text-ink">
                  {hit && hit.value !== null ? fmt(p.metric)(hit.value) : <span className="text-muted">—</span>}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
