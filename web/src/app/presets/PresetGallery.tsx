"use client";

import { useQueries } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo } from "react";
import { StatusBanner } from "@/components/screener/StatusBanner";
import { Chip } from "@/components/ui/Chip";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys, useMetrics, usePresets } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";
import { encodeScreen } from "@/lib/screen/codec";
import { describeNode, metricMap } from "@/lib/screen/describe";
import { universeChips } from "@/lib/screen/universe";
import type { MetricDefinition } from "@/lib/screen/types";

type Preset = components["schemas"]["Preset"];

/** Preset gallery (SPEC §3.1): a card per preset with summary, how to read, source and "Open". */
export function PresetGallery() {
  const list = usePresets();
  const metrics = useMetrics();
  const defs = useMemo(() => metricMap(metrics.data?.metrics ?? []), [metrics.data]);
  const details = useQueries({
    queries: (list.data?.presets ?? []).map((p) => ({
      queryKey: queryKeys.preset(p.id),
      queryFn: () => unwrap(api.GET("/api/presets/{preset_id}", { params: { path: { preset_id: p.id } } })),
      staleTime: Infinity,
    })),
  });

  return (
    <main className="mx-auto max-w-6xl space-y-4 px-4 py-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">Presets</h1>
        <p className="max-w-3xl text-sm text-muted">
          Starting points from published screens and common heuristics. Thresholds are starting points, not recommendations, and no preset
          claims a return. Each card says what the screen looks for and what it misses.
        </p>
      </header>

      <StatusBanner error={list.error ?? metrics.error} />

      {list.isPending ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" role="status" aria-label="Loading presets">
          {Array.from({ length: 3 }, (_, k) => (
            <div key={k} className="h-64 animate-pulse rounded bg-surface-2" />
          ))}
        </div>
      ) : (
        <>
          <p className="num text-xs text-muted">{formatCount(list.data?.presets.length ?? 0)} presets</p>
          <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {(list.data?.presets ?? []).map((p, i) => {
              const preset = details[i]?.data?.preset;
              return (
                <li key={p.id}>
                  {preset ? <PresetCard preset={preset} defs={defs} /> : <div className="h-64 animate-pulse rounded bg-surface-2" role="status" aria-label={`Loading ${p.name}`} />}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </main>
  );
}

function PresetCard({ preset, defs }: { preset: Preset; defs: Map<string, MetricDefinition> }) {
  const s = preset.screen;
  const filters = s.filters?.children ?? [];
  const narrowing = universeChips(s.universe).filter((c) => c.key !== "scope" && c.key !== "exchanges");
  return (
    <article aria-labelledby={`p-${preset.id}`} className="flex h-full flex-col gap-3 rounded border border-line bg-surface p-panel">
      <div className="space-y-1">
        <h2 id={`p-${preset.id}`} className="text-base font-semibold">
          {preset.name}
        </h2>
        <p className="text-sm">{preset.summary}</p>
      </div>

      <div className="space-y-1 text-xs">
        <p className="font-semibold tracking-widest text-muted uppercase">Screen</p>
        {filters.length === 0 ? (
          <p className="text-muted">No filters: ranking only.</p>
        ) : (
          <ul className="list-disc space-y-0.5 pl-4">
            {filters.map((f, i) => (
              <li key={i}>{describeNode(f, defs)}</li>
            ))}
          </ul>
        )}
        {s.rank && (
          <p className="text-muted">
            Ranked by {s.rank.factors.map((f) => defs.get(f.metric)?.name ?? f.metric).join(" and ")} (
            {s.rank.method === "rank_sum" ? "sum of ranks" : "percentile composite"}, within {s.rank.within})
          </p>
        )}
        {narrowing.length > 0 && (
          <div className="flex flex-wrap gap-1 pt-1">
            {narrowing.map((c) => (
              <Chip key={c.label}>{c.label}</Chip>
            ))}
          </div>
        )}
      </div>

      <details className="text-sm">
        <summary className="cursor-pointer text-xs font-semibold tracking-widest text-muted uppercase">How to read it</summary>
        <p className="mt-1 text-muted">{preset.how_to_read}</p>
      </details>

      <p className="text-xs text-muted">
        <span className="font-medium text-text">Source: </span>
        {preset.source}
      </p>

      <Link
        href={`/?s=${encodeScreen(s)}`}
        className="mt-auto inline-flex h-ctl items-center justify-center rounded bg-accent px-3 text-sm font-medium text-on-accent hover:brightness-110"
        aria-label={`Open ${preset.name} in the screener`}
      >
        Open in screener
      </Link>
    </article>
  );
}
