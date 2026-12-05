"use client";

import { useQueries } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";
import { isRedFlagPreset } from "@/components/company/RedFlags";
import { StatusBanner } from "@/components/screener/StatusBanner";
import { Figure } from "@/components/ui/Figure";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys, useMetrics, usePresets, useSnapshot } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";
import { encodeScreen } from "@/lib/screen/codec";
import { describeNode, metricMap } from "@/lib/screen/describe";
import { ScreenEngine } from "@/lib/screen/engine";
import { DEFAULT_UNIVERSE, universeChips } from "@/lib/screen/universe";
import type { MetricDefinition } from "@/lib/screen/types";

type Preset = components["schemas"]["Preset"];

// The default universe's rules: cards list only what a preset changes from them.
const DEFAULT_RULES = universeChips(DEFAULT_UNIVERSE).map((c) => c.label);

/** A rule label set inside a sentence: "Listed on NYSE…" → "listed on NYSE…"; "US companies…" stays. */
const inSentence = (label: string) => (/^[A-Z][a-z]/.test(label) ? label.charAt(0).toLowerCase() + label.slice(1) : label);

/**
 * Preset gallery (docs/glint-ui-upgrade.md Phase 4.10), set as a ruled list on the sheet: one
 * preset per row, its facts in three columns (the name and its count, what it looks for, what to
 * keep in mind). Each row is one link to the screener. The count is the browser engine over the
 * build's columns. Red-flag screens sit in their own group, since they're checks to run, not
 * lists to browse.
 */
export function PresetGallery() {
  const list = usePresets();
  const metrics = useMetrics();
  const snapshot = useSnapshot();
  const defs = useMemo(() => metricMap(metrics.data?.metrics ?? []), [metrics.data]);
  const engine = useMemo(() => (snapshot.data && metrics.data ? new ScreenEngine(snapshot.data, defs) : null), [snapshot.data, metrics.data, defs]);
  const details = useQueries({
    queries: (list.data?.presets ?? []).map((p) => ({
      queryKey: queryKeys.preset(p.id),
      queryFn: () => unwrap(api.GET("/api/presets/{preset_id}", { params: { path: { preset_id: p.id } } })),
      staleTime: Infinity,
    })),
  });
  const summaries = list.data?.presets ?? [];
  const groups = [
    { id: "screens", title: "Screens", note: null, items: summaries.map((p, i) => ({ p, i })).filter(({ p }) => !isRedFlagPreset(p.name)) },
    {
      id: "risk",
      title: "Risk checks",
      note: "Red-flag screens. Run candidates against them: each match is a question worth looking into. The company page shows which ones a company matches.",
      items: summaries.map((p, i) => ({ p, i })).filter(({ p }) => isRedFlagPreset(p.name)),
    },
  ].filter((g) => g.items.length > 0);

  return (
    <main className="mx-auto w-full max-w-page space-y-8 px-4 py-6 lg:px-gutter lg:py-8">
      <header className="max-w-measure space-y-2">
        <h1 className="text-title font-semibold text-ink">Presets</h1>
        <p className="text-prose text-ink-soft">
          Starting points from published screens and common heuristics. Open one to adjust its thresholds.
        </p>
        <p className="max-w-prose text-label text-muted">
          Every preset screens the default universe ({DEFAULT_RULES.map(inSentence).join(", ")}) unless its card says otherwise.
        </p>
      </header>

      <StatusBanner error={list.error ?? metrics.error} />

      {list.isPending ? (
        <div className="space-y-3" role="status" aria-label="Loading presets">
          <Figure name="slow" play on="ground" className="w-20" />
          <div className="divide-y divide-line border-t-2 border-rule bg-paper">
            {Array.from({ length: 3 }, (_, k) => (
              <div key={k} className="p-panel">
                <div className="skeleton h-28" />
              </div>
            ))}
          </div>
        </div>
      ) : (
        groups.map((g) => (
          <section key={g.id} aria-labelledby={`g-${g.id}`} className="space-y-3">
            <div className="flex items-baseline gap-2">
              <h2 id={`g-${g.id}`} className="text-section font-semibold text-ink">
                {g.title}
              </h2>
              <span className="text-label text-muted tabular-nums">{formatCount(g.items.length)}</span>
            </div>
            {g.note && <p className="max-w-prose text-label text-ink-soft">{g.note}</p>}
            <ul className="divide-y divide-line border-t-2 border-rule bg-paper">
              {g.items.map(({ p, i }) => {
                const preset = details[i]?.data?.preset;
                return (
                  <li key={p.id}>
                    {preset ? (
                      <PresetCard preset={preset} defs={defs} engine={engine} risk={g.id === "risk"} />
                    ) : (
                      <div className="p-panel" role="status" aria-label={`Loading ${p.name}`}>
                        <div className="skeleton h-28" />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))
      )}
    </main>
  );
}

function PresetCard({ preset, defs, engine, risk }: { preset: Preset; defs: Map<string, MetricDefinition>; engine: ScreenEngine | null; risk: boolean }) {
  const s = preset.screen;
  const filters = s.filters?.children ?? [];
  const narrowing = universeChips(s.universe).filter((c) => !DEFAULT_RULES.includes(c.label));
  const [more, setMore] = useState(false);
  const count = useMemo(() => {
    if (!engine) return null;
    const funnel = engine.evaluate(s, { nearMisses: false, rank: false }).funnel;
    return funnel[funnel.length - 1]?.remaining ?? null;
  }, [engine, s]);
  const name = risk ? preset.name.replace(/\s*\(red flags\)\s*$/i, "") : preset.name;
  const id = `p-${preset.id}`;

  return (
    // The title's link stretches over the whole row (after:inset-0); the one other control sits above it.
    // Three columns from lg: the name, its summary and count; what it looks for; what to keep in mind.
    <article
      aria-labelledby={id}
      className="group relative grid gap-x-8 gap-y-4 px-panel py-5 transition-colors duration-150 ease-out hover:bg-row-hover has-[a:focus-visible]:shadow-[var(--focus-ring)] lg:grid-cols-[15rem_minmax(0,1fr)_minmax(0,1.25fr)]"
    >
      <div className="space-y-3">
        <div className="space-y-1">
          <h3 id={id} className="text-prose font-semibold text-ink">
            <Link href={`/screener?s=${encodeScreen(s)}`} className="after:absolute after:inset-0 focus-visible:shadow-none" aria-label={`Open ${preset.name} in the screener`}>
              {name}
            </Link>
          </h3>
          <p className="text-label text-ink-soft">{preset.summary}</p>
        </div>

        <p className="text-label text-ink-soft" aria-live="polite">
          {count === null ? (
            <span className="text-muted">Counting…</span>
          ) : filters.length === 0 ? (
            <>
              Ranks <span className="num font-semibold text-ink">{formatCount(count)}</span> {count === 1 ? "company" : "companies"} in this build
            </>
          ) : (
            <>
              <span className="num font-semibold text-ink">{formatCount(count)}</span> {count === 1 ? "company matches" : "companies match"} in this build
            </>
          )}
        </p>
        {/* What the row does when clicked; the link above says it to screen readers. */}
        <span aria-hidden className="inline-block text-label text-ink-soft underline decoration-line-strong underline-offset-4 group-hover:text-ink group-hover:decoration-ink">
          Open in the screener
        </span>
      </div>

      <div className="space-y-1">
        <h4 className="text-label font-medium text-muted">Looks for</h4>
        {filters.length === 0 ? (
          <p className="text-label text-ink-soft">No filters: a ranking of the whole universe.</p>
        ) : (
          <ul className="space-y-0.5 text-label text-ink-soft">
            {filters.map((f, i) => (
              <li key={i} className="flex gap-1.5">
                <span aria-hidden className="mt-2 inline-block size-1 shrink-0 bg-muted" />
                <span>{describeNode(f, defs)}</span>
              </li>
            ))}
          </ul>
        )}
        {s.rank && (
          <p className="text-label text-ink-soft">
            Ranked by {s.rank.factors.map((f) => defs.get(f.metric)?.name ?? f.metric).join(" and ")}, {s.rank.method === "rank_sum" ? "sum of ranks" : "average percentile"}{" "}
            within the {s.rank.within}.
          </p>
        )}
        {narrowing.length > 0 && <p className="text-label text-ink-soft">Also limits the universe: {narrowing.map((c) => inSentence(c.label)).join(", ")}.</p>}
      </div>

      <div className="space-y-1">
        <h4 className="text-label font-medium text-muted">Keep in mind</h4>
        <p id={`${id}-read`} className={`text-label text-ink-soft ${more ? "" : "line-clamp-3"}`}>
          {preset.how_to_read}
        </p>
        <button
          type="button"
          onClick={() => setMore((m) => !m)}
          aria-expanded={more}
          aria-controls={`${id}-read`}
          className="relative z-10 inline-flex min-h-8 items-center rounded-control text-label text-brand underline underline-offset-4"
        >
          {more ? "Show less" : "Read more"}
        </button>
        {preset.misses && preset.misses.length > 0 && (
          <>
            <h4 className="pt-1 text-label font-medium text-muted">What it misses</h4>
            <ul className="list-[square] space-y-0.5 pl-4 text-label text-ink-soft marker:text-muted">
              {preset.misses.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </>
        )}
        <p className="pt-2 text-meta text-muted">Source: {preset.source}</p>
      </div>
    </article>
  );
}
