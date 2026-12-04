"use client";

import { useState } from "react";
import { DragGrid } from "@/components/charts/DragGrid";
import { Histogram, Meter, PercentileTick, Sieve, Sparkline, type Bin } from "@/components/charts/marks";
import { PriceChart, type PriceSeries } from "@/components/charts/PriceChart";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { Provenance } from "@/components/ui/Provenance";
import { formatValue } from "@/lib/format";
import type { Theme } from "@/lib/tokens";

// Chart wrappers with hand-written sample inputs (SYN tickers). The two price series are built
// from a fixed list of daily moves so the page needs no network; they are labelled as samples
// and never reach a real company page.

const MOVES = [0.4, -0.2, 0.9, -1.1, 0.3, 0.6, -0.4, 1.2, -0.8, 0.5, 0.2, -0.3, 0.7, -0.5, 1.0, 0.1, -0.9, 0.6, 0.4, -0.2];
function sampleCloses(start: number, scale: number, shift: number): { time: string; value: number }[] {
  let v = start;
  return Array.from({ length: 120 }, (_, i) => {
    const d = new Date(Date.UTC(2026, 5, 1) + i * 86_400_000);
    if (i > 0) v *= 1 + (scale * (MOVES[(i + shift) % MOVES.length] as number)) / 100;
    return { time: d.toISOString().slice(0, 10), value: Math.round(v * 100) / 100 };
  });
}
const SUBJECT: PriceSeries = { id: "SYN0001", label: "SYN0001 (sample)", points: sampleCloses(27.94, 1, 0) };
const BENCH: PriceSeries = { id: "SYNIDX", label: "Sample index", points: sampleCloses(512.3, 0.5, 7) };
export const ONE: PriceSeries[] = [SUBJECT];
const TWO: PriceSeries[] = [SUBJECT, BENCH];
const PINS = [
  { time: "2026-07-30", label: "Q" },
  { time: "2026-09-12", label: "K" },
];

const BINS: Bin[] = [3, 6, 11, 18, 30, 44, 61, 70, 66, 52, 40, 28, 19, 12, 7, 4].map((count, i) => ({ x0: -0.1 + i * 0.025, x1: -0.1 + (i + 1) * 0.025, count }));

export function ChartSamples({ theme }: { theme: Theme }) {
  const [compare, setCompare] = useState(false);
  const [order, setOrder] = useState(["sieve", "hist", "small"]);
  return (
    <div data-theme={theme} data-chart-column={theme} className="min-w-0 space-y-4 rounded-sheet border border-line p-4">
      <Panel
        title="Price chart"
        meta={<Provenance kind="illustrative" detail="Sample closes, not a real price" />}
        actions={
          <Button variant="ghost" aria-pressed={compare} onClick={() => setCompare((c) => !c)}>
            {compare ? "Hide comparison" : "Compare with the index"}
          </Button>
        }
      >
        <PriceChart label={`SYN0001 sample closes${compare ? " against a sample index, as % change" : ""}`} series={compare ? TWO : ONE} percent={compare} markers={PINS} />
        <p className="mt-1 text-meta text-muted">Lightweight Charts with TradingView&apos;s attribution logo. Pins mark filings (Q = 10-Q, K = 10-K).</p>
      </Panel>

      <DragGrid
        label={`Sample panels (${theme})`}
        order={order}
        onReorder={setOrder}
        items={[
          {
            id: "sieve",
            title: "Sieve",
            render: (handle) => (
              <Panel title="Sieve" handle={handle} meta={<Provenance kind="illustrative" detail="Sample counts" />}>
                <Sieve
                  label="Sample sieve"
                  universe={4812}
                  stages={[
                    { label: "Universe", kept: 4812, failed: 0, noData: 0 },
                    { label: `ROIC ≥ ${formatValue("frac", 0.15)}`, kept: 1104, failed: 931, noData: 2777 },
                    { label: `FCF yield ≥ ${formatValue("frac", 0.05)}`, kept: 287, failed: 721, noData: 96 },
                  ]}
                />
              </Panel>
            ),
          },
          {
            id: "hist",
            title: "Histogram",
            render: (handle) => (
              <Panel title="Histogram" handle={handle} meta={<Provenance kind="illustrative" detail="Sample bins" />}>
                <Histogram label="Sample ROIC distribution with a threshold at 15%" bins={BINS} threshold={0.15} keep="above" unit="frac" />
              </Panel>
            ),
          },
          {
            id: "small",
            title: "Small marks",
            span: 2,
            render: (handle) => (
              <Panel title="Small marks" handle={handle} meta={<Provenance kind="illustrative" detail="Sample values" />}>
                <div className="grid gap-4 sm:grid-cols-3">
                  <div className="space-y-1">
                    <p className="text-meta text-muted">Percentile tick</p>
                    <PercentileTick p={0.87} label="Sample ROIC" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-meta text-muted">Sparklines</p>
                    <Sparkline label="SYN0001 sample closes" values={SUBJECT.points.map((p) => p.value)} />{" "}
                    <Sparkline label="SYN0002 sample closes" values={[10, 9.6, 9.8, 9.1, 8.7, 8.9, 8.2]} />
                  </div>
                  <div className="space-y-1">
                    <p className="text-meta text-muted">Meter</p>
                    <Meter value={0.42} />
                  </div>
                </div>
              </Panel>
            ),
          },
        ]}
      />
      <p className="text-meta text-muted">Drag a panel by its handle, or focus the handle and use Space and the arrow keys.</p>
    </div>
  );
}
