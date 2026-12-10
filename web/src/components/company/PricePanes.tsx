"use client";

import { useEffect, useRef } from "react";
import type { IChartApi, ISeriesApi, Time } from "lightweight-charts";
import type { PriceSeries } from "@/components/charts/PriceChart";
import { formatDate, formatPrice } from "@/lib/format";
import { barOnOrAfter, nextStop } from "@/lib/panes";
import { useTokenColors } from "@/lib/tokens.dom";
import { tickText } from "./axis";

// The price against SPY with the fundamentals panes under it (HANDOFF.md §5, screener detail;
// WT-53 step 3): one Lightweight Charts chart, so the crosshair is one crosshair through every
// pane. It draws only what it is given: the build's daily closes and the build's metric history,
// each point at its period end. A pane with nothing to draw says so inside the pane.

export type PaneData = {
  id: string;
  label: string;
  color: "chart-a" | "chart-b" | "chart-c";
  /** Oldest first, no nulls (a missing period is a gap, not a zero). */
  points: { time: string; value: number }[];
  format: (v: number) => string;
  /** Said inside the pane when it has no points. */
  emptyNote: string;
};

const COLORS = ["chart-a", "chart-b", "chart-c", "muted", "ink", "line", "line-strong", "hand"] as const;
const withAlpha = (rgba: string, a: number) => rgba.replace(/[\d.]+\)$/, `${a})`);
const SIZES = { wide: { price: 240, pane: 96 }, narrow: { price: 200, pane: 84 } } as const;
const AXIS = 30;
/** Pixels between a pane's top edge and its title. */
const TITLE_GAP = 7;
/** Pixels kept free after the last bar, so the last date label fits beside the price scale. */
const LAST_LABEL_ROOM = 26;

export function PricePanes({
  label,
  price,
  panes,
  stops,
  at,
  onAt,
}: {
  /** The accessible name of the chart. */
  label: string;
  price: PriceSeries[];
  panes: PaneData[];
  /** The dates the arrow keys step through (period ends inside the price window). */
  stops: string[];
  /** The date the readout is for; null is the latest period. */
  at: string | null;
  onAt: (date: string | null, via: "pointer" | "key") => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const subject = useRef<ISeriesApi<"Area"> | null>(null);
  const colors = useTokenColors(box, COLORS);
  const onAtRef = useRef(onAt);
  useEffect(() => {
    onAtRef.current = onAt;
  });

  useEffect(() => {
    const el = box.current;
    if (!el || !colors) return;
    let disposed = false;
    void import("lightweight-charts").then((lc) => {
      if (disposed) return;
      const size = el.clientWidth < 560 ? SIZES.narrow : SIZES.wide;
      el.style.height = `${size.price + panes.length * size.pane + AXIS}px`;
      const c = lc.createChart(el, {
        autoSize: true,
        layout: { attributionLogo: true, background: { type: lc.ColorType.Solid, color: "transparent" }, fontFamily: "IBM Plex Sans, system-ui, sans-serif", textColor: colors.muted },
        grid: { vertLines: { visible: false }, horzLines: { color: colors.line } },
        crosshair: { mode: lc.CrosshairMode.Normal, vertLine: { color: colors["line-strong"], labelBackgroundColor: colors.ink }, horzLine: { color: colors["line-strong"], labelBackgroundColor: colors.ink } },
        // Labels at the top and bottom of a scale are moved inside the pane, never cut by its edge.
        rightPriceScale: { borderVisible: false, ensureEdgeTickMarksVisible: true },
        timeScale: {
          borderVisible: false,
          // Room for the last date's label, which is centred on the last bar and was cut at the edge.
          rightOffsetPixels: LAST_LABEL_ROOM,
          // A day inside a month carries its month ("2 Jul"); the library's own label is a bare "2".
          tickMarkFormatter: (time: Time, type: number) =>
            tickText(time, type === lc.TickMarkType.Year ? "year" : type === lc.TickMarkType.Month ? "month" : "day"),
        },
      });
      const tone = (name: "chart-a" | "chart-b" | "chart-c") => colors[name];

      // Pane 0: the company (area) and SPY (dashed), both as % change from the first close shown.
      const [first, ...rest] = price;
      if (first) {
        subject.current = c.addSeries(lc.AreaSeries, { lineWidth: 2, priceLineVisible: false, lineColor: tone(first.color ?? "chart-a"), topColor: withAlpha(tone(first.color ?? "chart-a"), 0.16), bottomColor: withAlpha(tone(first.color ?? "chart-a"), 0) }, 0);
        subject.current.setData(first.points.map((p) => ({ time: p.time as Time, value: p.value })));
      }
      for (const s of rest) {
        const l = c.addSeries(lc.LineSeries, { lineWidth: 2, lineStyle: lc.LineStyle.Dashed, priceLineVisible: false, color: tone(s.color ?? "chart-b") }, 0);
        l.setData(s.points.map((p) => ({ time: p.time as Time, value: p.value })));
      }
      if (price.length > 1) c.priceScale("right", 0).applyOptions({ mode: lc.PriceScaleMode.Percentage });

      // One pane per metric: a stepped line, because a figure holds from the end of its period until
      // the next period ends. Each pane has its own scale, in plain numbers (the top pane is the one in %).
      panes.forEach((p, i) => {
        const priceFormat = { type: "custom" as const, formatter: (v: number) => p.format(v), minMove: 0.0001 };
        const s = c.addSeries(lc.LineSeries, { color: tone(p.color), lineWidth: 2, lineType: lc.LineType.WithSteps, pointMarkersVisible: true, priceLineVisible: false, lastValueVisible: false, priceFormat }, i + 1);
        s.setData(p.points.map((x) => ({ time: x.time as Time, value: x.value })));
        c.priceScale("right", i + 1).applyOptions({ mode: lc.PriceScaleMode.Normal, borderVisible: false, ensureEdgeTickMarksVisible: true, scaleMargins: { top: 0.34, bottom: 0.12 } });
      });

      const all = c.panes();
      all[0]?.setStretchFactor(size.price);
      panes.forEach((_, i) => all[i + 1]?.setStretchFactor(size.pane));
      // A pane's title sits a few pixels under the pane's top edge: a first line holding one space is the gap (the library skips a line with no text at all, so an empty one adds nothing).
      // Set flush to the top it ran through the line that separates the panes.
      const title = (i: number, text: string) => {
        const pane = all[i];
        if (pane)
          lc.createTextWatermark(pane, {
            horzAlign: "left",
            vertAlign: "top",
            lines: [
              { text: " ", color: colors.muted, fontSize: 1, lineHeight: TITLE_GAP },
              { text, color: colors.muted, fontSize: 12 },
            ],
          });
      };
      title(0, price.length > 1 ? `${first?.label ?? ""} against SPY, % change` : (first?.label ?? ""));
      panes.forEach((p, i) => title(i + 1, p.points.length > 0 ? p.label : `${p.label}: ${p.emptyNote}`));

      c.timeScale().fitContent();
      // A pointer moves the readout; a crosshair placed by the keyboard doesn't fire this as one.
      c.subscribeCrosshairMove((param) => {
        if (param.time === undefined) {
          if (param.sourceEvent === undefined && param.point === undefined) onAtRef.current(null, "pointer");
          return;
        }
        if (param.sourceEvent) onAtRef.current(String(param.time), "pointer");
      });
      chart.current = c;
      el.querySelector<HTMLAnchorElement>('a[href*="tradingview"]')?.setAttribute("aria-label", "Charting by TradingView");
      el.dataset.panes = String(c.panes().length); // one chart, so one crosshair through every pane
      el.dataset.ready = "true";
    });
    return () => {
      disposed = true;
      chart.current?.remove();
      chart.current = null;
      subject.current = null;
      delete el.dataset.ready;
      delete el.dataset.panes;
    };
  }, [price, panes, colors]);

  const bars = price[0]?.points ?? [];
  const onKeyDown = (e: React.KeyboardEvent) => {
    const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    let to: string | null | undefined;
    if (dir !== 0) to = nextStop(stops, at, dir);
    else if (e.key === "Home") to = stops[0];
    else if (e.key === "End") to = stops.at(-1);
    else if (e.key === "Escape") {
      chart.current?.clearCrosshairPosition();
      onAt(null, "key");
      return;
    } else return;
    e.preventDefault();
    if (!to) return;
    onAt(to, "key");
    const bar = barOnOrAfter(bars.map((b) => ({ date: b.time, value: b.value })), to) as { date: string; value: number } | undefined;
    if (bar && subject.current && chart.current) chart.current.setCrosshairPosition(bar.value, bar.date as Time, subject.current);
  };

  const a = bars[0];
  const z = bars.at(-1);
  return (
    <figure aria-label={label} className="m-0">
      <div
        role="group"
        tabIndex={0}
        aria-label={`${label}. Left and right arrow keys step through period ends; Home and End jump to the first and last; Escape returns to the latest.`}
        onKeyDown={onKeyDown}
        className="rounded-control bg-well p-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-hand">
        <div ref={box} data-price-panes="" className="w-full" />
      </div>
      <figcaption className="sr-only">
        {a && z ? `${price[0]?.label}: ${formatPrice(a.value)} at the close of ${formatDate(a.time)}, ${formatPrice(z.value)} at the close of ${formatDate(z.time)}. The values under the chart are the same figures in text.` : "No closes to draw."}
      </figcaption>
    </figure>
  );
}
