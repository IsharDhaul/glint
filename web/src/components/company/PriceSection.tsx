"use client";

import { useMemo } from "react";
import { PriceChart, type PriceSeries } from "@/components/charts/PriceChart";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/States";
import { DateText } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { usePrices } from "@/lib/api/hooks";
import { formatCount, formatDate } from "@/lib/format";

/**
 * Daily closes against SPY, as % change from the first close shown (HANDOFF.md §5, screener
 * detail). Prices are tier 2 and say so. The chart draws only the build's bars; with no bars for
 * the company there is no chart, and the section says why.
 */
export function PriceSection({ ticker }: { ticker: string }) {
  const own = usePrices(ticker);
  const spy = usePrices("SPY");
  const series = useMemo<PriceSeries[]>(() => {
    if (!own.data) return [];
    const out: PriceSeries[] = [{ id: ticker, label: ticker, points: own.data.bars.map((b) => ({ time: b.date, value: b.close })) }];
    if (spy.data) out.push({ id: "SPY", label: "SPY", color: "chart-b", points: spy.data.bars.map((b) => ({ time: b.date, value: b.close })) });
    return out;
  }, [own.data, spy.data, ticker]);
  const missing = own.error instanceof ApiError && own.error.status === 404;

  return (
    <section aria-label="Price" className="space-y-3 rounded-panel border border-line bg-paper p-5 shadow-card">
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
      ) : !own.data ? (
        <Skeleton shape="block" className="h-64" />
      ) : (
        <>
          <div className="rounded-control bg-well p-2">
            <PriceChart label={`${ticker} daily closes${series.length > 1 ? " against SPY, as % change from the first close shown" : ""}`} series={series} percent={series.length > 1} height={280} />
          </div>
          <p className="text-meta text-muted">
            {formatCount(own.data.bars.length)} sessions to <DateText iso={own.data.as_of}>{formatDate(own.data.as_of)}</DateText>.{" "}
            {own.data.adjusted ? "Closes are adjusted for splits." : "Closes are unadjusted."} Both lines are % change from the first close shown, price only
            (no dividends).{spy.error ? " SPY didn't load, so only the company is drawn." : ""}
          </p>
        </>
      )}
    </section>
  );
}
