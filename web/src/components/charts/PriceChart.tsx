"use client";

import { useEffect, useRef } from "react";
import type { IChartApi, ISeriesApi, ISeriesMarkersPluginApi, Time } from "lightweight-charts";
import { formatDate, formatPrice } from "@/lib/format";
import { useTokenColors } from "@/lib/tokens.dom";
import { useStableCallback } from "@/lib/useStableCallback";

// The price chart (PLAN.md D12): Lightweight Charts for time series, with TradingView's
// attribution logo on (its licence asks for the notice; the logo meets it). It draws only what
// it's given: daily closes from the build (WT-20's /api/prices), never a generated series.

export type PricePoint = { time: string; value: number };
export type PriceSeries = { id: string; label: string; color?: "chart-a" | "chart-b" | "chart-c"; points: PricePoint[] };
/** A filing pin: the day Glint read a filing (10-K, 10-Q…). */
export type PriceMarker = { time: string; label: string };

const COLORS = ["chart-a", "chart-b", "chart-c", "muted", "ink", "line", "line-strong", "hand"] as const;
type Colors = Record<(typeof COLORS)[number], string>;

const withAlpha = (rgba: string, a: number) => rgba.replace(/[\d.]+\)$/, `${a})`);

/**
 * `series[0]` is the subject (an area); the rest are comparisons (dashed lines). With `percent`,
 * every series is drawn as % change from the first visible close, which is how two prices compare.
 */
export function PriceChart({
  label,
  series,
  markers = [],
  percent = false,
  height = 260,
}: {
  /** The accessible name: "SYN0001 daily closes". */
  label: string;
  series: PriceSeries[];
  markers?: PriceMarker[];
  percent?: boolean;
  height?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const area = useRef<ISeriesApi<"Area"> | null>(null);
  const lines = useRef<ISeriesApi<"Line">[]>([]);
  const pins = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const colors = useTokenColors(box, COLORS);
  const ready = colors !== null;

  // Paint with the current theme's colours; runs after creation and whenever the theme changes.
  const paint = useStableCallback((c: Colors) => {
    const ch = chart.current;
    if (!ch) return;
    const tone = (i: number) => c[series[i]?.color ?? (i === 0 ? "chart-a" : i === 1 ? "chart-c" : "chart-b")];
    ch.applyOptions({
      layout: { textColor: c.muted },
      grid: { vertLines: { visible: false }, horzLines: { color: c.line } },
      crosshair: { vertLine: { color: c["line-strong"], labelBackgroundColor: c.ink }, horzLine: { color: c["line-strong"], labelBackgroundColor: c.ink } },
    });
    area.current?.applyOptions({ lineColor: tone(0), topColor: withAlpha(tone(0), 0.16), bottomColor: withAlpha(tone(0), 0) });
    lines.current.forEach((l, i) => l.applyOptions({ color: tone(i + 1) }));
    pins.current?.setMarkers(markers.map((m) => ({ time: m.time as Time, position: "aboveBar", shape: "circle", color: c.hand, text: m.label })));
  });

  // Create once colours are known, and again when the data changes.
  useEffect(() => {
    const el = box.current;
    if (!el || !ready) return;
    let disposed = false;
    void import("lightweight-charts").then((lc) => {
      if (disposed) return;
      const c = lc.createChart(el, {
        autoSize: true,
        layout: { attributionLogo: true, background: { type: lc.ColorType.Solid, color: "transparent" }, fontFamily: "IBM Plex Sans, system-ui, sans-serif" },
        rightPriceScale: { mode: percent ? lc.PriceScaleMode.Percentage : lc.PriceScaleMode.Normal, borderVisible: false },
        timeScale: { borderVisible: false },
        crosshair: { mode: lc.CrosshairMode.Magnet },
        localization: percent ? undefined : { priceFormatter: (v: number) => formatPrice(v) },
      });
      const [subject, ...rest] = series;
      if (subject) {
        area.current = c.addSeries(lc.AreaSeries, { lineWidth: 2, priceLineVisible: false });
        area.current.setData(subject.points.map((p) => ({ time: p.time as Time, value: p.value })));
        if (markers.length) pins.current = lc.createSeriesMarkers(area.current, []);
      }
      lines.current = rest.map((s) => {
        const l = c.addSeries(lc.LineSeries, { lineWidth: 2, lineStyle: lc.LineStyle.Dashed, priceLineVisible: false });
        l.setData(s.points.map((p) => ({ time: p.time as Time, value: p.value })));
        return l;
      });
      c.timeScale().fitContent();
      chart.current = c;
      // The logo is a link with no text: give it a name for screen readers.
      el.querySelector<HTMLAnchorElement>('a[href*="tradingview"]')?.setAttribute("aria-label", "Charting by TradingView");
      if (colors) paint(colors);
      el.dataset.ready = "true";
    });
    return () => {
      disposed = true;
      chart.current?.remove();
      chart.current = null;
      area.current = null;
      lines.current = [];
      pins.current = null;
      delete el.dataset.ready;
    };
    // `colors` only gates the first draw; theme changes repaint below without recreating.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series, markers, percent, ready]);

  useEffect(() => {
    if (colors) paint(colors);
  }, [colors, paint]);

  const main = series[0]?.points ?? [];
  const a = main[0];
  const b = main.at(-1);
  return (
    <figure aria-label={label} className="m-0">
      <div ref={box} data-price-chart="" style={{ height }} className="w-full" />
      <figcaption className="sr-only">
        {a && b
          ? `${series[0]?.label}: ${formatPrice(a.value)} at the close of ${formatDate(a.time)}, ${formatPrice(b.value)} at the close of ${formatDate(b.time)}.`
          : "No closes to draw."}
        {series.length > 1 && ` Compared with ${series.slice(1).map((s) => s.label).join(", ")}.`}
        {markers.length > 0 && ` Filing pins: ${markers.map((m) => `${m.label} on ${formatDate(m.time)}`).join("; ")}.`}
      </figcaption>
    </figure>
  );
}
