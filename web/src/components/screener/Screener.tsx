"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { SieveBar } from "@/components/ui/SieveBar";
import { api, unwrap } from "@/lib/api/client";
import { exportScreen, queryKeys, useMeta, useMetrics, usePresets, useScreen, useSectors } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";
import { nextSort, responseBadges, responseColumns, setColumns, userColumns, withBadgeColumns } from "@/lib/screen/columns";
import { effectiveUniverse } from "@/lib/screen/defaults";
import { metricMap } from "@/lib/screen/describe";
import { addFilter, addOrGroup, getAt, newCondition, removeAt, runnable, updateAt, type NodePath } from "@/lib/screen/filters";
import { isGroup, type Condition, type Screen } from "@/lib/screen/types";
import { stepLabel } from "@/lib/screen/funnel";
import { shareUrl } from "@/lib/screen/url";
import { useUiUrlState } from "@/lib/screen/useUiUrlState";
import { onCommand, type GlintCommand } from "@/lib/commands";
import { encodeScreen } from "@/lib/screen/codec";
import { useRouter, useSearchParams } from "next/navigation";
import { useScreenUrlState } from "@/lib/screen/useScreenUrlState";
import { useDebounced } from "@/lib/useDebounced";
import { Tooltip } from "@/components/ui/Tooltip";
import { ColumnPicker } from "./ColumnPicker";
import { CompanyDrawer } from "./CompanyDrawer";
import { FilterPanel, type PickTarget } from "./FilterPanel";
import { MetricPicker } from "./MetricPicker";
import { NearMisses } from "./NearMisses";
import { ResultsTable } from "./ResultsTable";
import { StatusBanner } from "./StatusBanner";
import { Toolbar } from "./Toolbar";

type Universe = components["schemas"]["Universe"];

/** Typing in an input, select or editable area: global shortcuts stay out of the way. */
function typingIn(el: EventTarget | null): boolean {
  return el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName));
}

/** The main screen (SPEC §3.2): top bar, filter panel, sieve, results, near misses, drawer. */
export function Screener() {
  // The screen lives in ?s=: shared links open it, each settled edit is a history entry.
  const [screen, setScreen, { brokenLink }] = useScreenUrlState();
  // The selected ticker and open drawer live in ?t= and ?d=1 (replace, not push).
  const ui = useUiUrlState();
  const ticker = ui.drawer ? ui.ticker : null;
  const setTicker = (t: string | null) => ui.set(t ? { ticker: t, drawer: true } : { ticker: ui.ticker, drawer: false });
  const router = useRouter();
  const params = useSearchParams();
  const [highlight, setHighlight] = useState<number | null>(null);
  const [pick, setPick] = useState<PickTarget | null>(null);
  const qc = useQueryClient();

  const meta = useMeta();
  const metricsQ = useMetrics();
  const presets = usePresets();
  const sectorsQ = useSectors();
  const metrics = useMemo(() => metricMap(metricsQ.data?.metrics ?? []), [metricsQ.data]);

  // Only complete filters run; edits settle for 250 ms before a request goes out. The results
  // say "Updating…" from the keystroke (§5.10: < 500 ms perceived; decisions/WT-09.md).
  const run = useMemo(() => runnable(screen, metrics), [screen, metrics]);
  const settled = useDebounced(run, 250);
  const result = useScreen(metricsQ.data ? withBadgeColumns(settled.screen, metrics) : null);

  const fresh = result.data;

  // New-entrant glint: rows not in the previous result set shimmer once (never on first load).
  const [glint, setGlint] = useState<{ seen: typeof fresh; seenScreen: Screen; tickers: Set<string>; fresh: Set<string> }>({
    seen: undefined,
    seenScreen: settled.screen,
    tickers: new Set(),
    fresh: new Set(),
  });
  if (fresh && !result.isPlaceholderData && fresh !== glint.seen) {
    const tickers = new Set(fresh.results.map((r) => r.ticker));
    const entered = glint.seen ? new Set([...tickers].filter((t) => !glint.tickers.has(t))) : new Set<string>();
    setGlint({ seen: fresh, seenScreen: settled.screen, tickers, fresh: entered });
  }
  // API down: React Query drops placeholder rows once the request fails, but §3.3 keeps the last
  // results on screen, greyed out. glint.seen is the last successful response.
  const data = fresh ?? (result.isError ? glint.seen : undefined);
  // Label kept rows with the screen that produced them, not the newer one that failed.
  const dataScreen = fresh && !result.isPlaceholderData ? settled.screen : glint.seenScreen;
  const badges = useMemo(() => (data ? responseBadges(data) : []), [data]);
  const stale = result.isPlaceholderData || (result.isError && data !== undefined) || settled !== run;
  // Cards show their own step only for a current response; while stale they say "Updating…".
  const steps = settled.stepOf.map((s) => (s !== null && !result.isPlaceholderData && !result.isError ? (data?.funnel[s] ?? null) : null));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || typingIn(e.target) || document.querySelector('[role="dialog"][aria-modal="true"]:not([inert])')) return;
      if (e.key === "f") {
        e.preventDefault();
        setPick({ mode: "add" });
      } else if ((e.key === "j" || e.key === "k") && !(e.target instanceof Element && e.target.closest("tbody tr"))) {
        // From anywhere on the page, j/k jump into the results at the current row; once a row
        // has focus, the table's own handler moves between rows.
        const row = document.querySelector<HTMLElement>('[data-testid="results-scroll"] tbody tr[tabindex="0"]');
        if (row) {
          e.preventDefault();
          row.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const loadPreset = async (id: string) => {
    const res = await qc.fetchQuery({
      queryKey: queryKeys.preset(id),
      queryFn: () => unwrap(api.GET("/api/presets/{preset_id}", { params: { path: { preset_id: id } } })),
      staleTime: Infinity,
    });
    setScreen(res.preset.screen);
    setTicker(null);
  };

  const patchUniverse = (patch: Partial<Universe>) =>
    setScreen((s) => ({ ...s, universe: { ...effectiveUniverse(s.universe), ...patch } }));

  const onPicked = (metric: string) => {
    const target = pick;
    setPick(null);
    if (!target) return;
    const c = newCondition(metric, metrics);
    setScreen((s) => {
      switch (target.mode) {
        case "add":
          return addFilter(s, c);
        case "new_or":
          return addOrGroup(s, c);
        case "add_to_group":
          return addFilter(s, c, target.top);
        case "replace": {
          // Keep the missing policy when swapping metrics; the value's meaning changes, so it resets.
          const old = getAt(s, target.path);
          return updateAt(s, target.path, old && !isGroup(old) ? { ...c, missing: old.missing } : c);
        }
      }
    });
  };

  const onUpdate = (path: NodePath, c: Condition) => setScreen((s) => updateAt(s, path, c));
  const onRemove = (path: NodePath) => setScreen((s) => removeAt(s, path));

  /** Sieve click: the universe tray goes to the universe chips; a filter tray to its card. */
  const jumpToStep = (stepIndex: number) => {
    const smooth = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (stepIndex === 0) {
      const chips = document.getElementById("universe-chips");
      chips?.scrollIntoView({ behavior: smooth, block: "center" });
      chips?.focus({ preventScroll: true });
      return;
    }
    const i = settled.stepOf.indexOf(stepIndex);
    if (i < 0) return;
    setHighlight(i);
    const card = document.getElementById(`filter-${i}`);
    card?.scrollIntoView({ behavior: smooth, block: "center" });
    card?.focus({ preventScroll: true });
    setTimeout(() => setHighlight((h) => (h === i ? null : h)), 1500);
  };
  const labelFor = (s: { filter_path: (string | number)[] | null; label: string }) => stepLabel(s, dataScreen, metrics);

  const doExport = async () => {
    // Export what the table shows: the visible columns, badges included (SPEC §2.12).
    const { blob, filename } = await exportScreen(withBadgeColumns(run.screen, metrics));
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    // Revoke later: some browsers (Safari, Firefox) cancel a download whose URL is revoked at once.
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  // Palette commands (CommandPalette sends them while the screener is mounted).
  const commandRef = useRef<(c: GlintCommand) => void>(() => {});
  useEffect(() => {
    commandRef.current = (c: GlintCommand) => {
      if (c.kind === "open-company") setTicker(c.ticker);
      else if (c.kind === "apply-preset") void loadPreset(c.id);
      else if (c.kind === "add-filter") setScreen((s) => addFilter(s, newCondition(c.metric, metrics)));
      else if (c.kind === "share") void navigator.clipboard.writeText(shareUrl(window.location.origin, screen, { ticker: ui.ticker, drawer: ui.drawer }));
      else if (c.kind === "export") void doExport();
    };
  });
  useEffect(() => onCommand((c) => commandRef.current(c)), []);

  // ?preset=<id> (the palette, off the screener): load it once, then drop the param.
  const presetParam = params.get("preset");
  useEffect(() => {
    if (!presetParam) return;
    const url = new URL(window.location.href);
    url.searchParams.delete("preset");
    window.history.replaceState(null, "", url.pathname + url.search);
    void loadPreset(presetParam);
    // loadPreset is stable enough for a one-shot on the param; re-running on its identity would loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetParam]);

  return (
    <div className="flex min-h-[calc(100vh-7rem)] flex-col">
      <Toolbar
        screen={screen}
        onUniverse={patchUniverse}
        presets={presets.data?.presets ?? []}
        onPreset={(id) => void loadPreset(id)}
        buildCount={meta.data?.universe_counts?.companies ?? null}
        excluded={data?.funnel[0]?.removed ?? null}
        onExport={doExport}
        onShare={() => navigator.clipboard.writeText(shareUrl(window.location.origin, screen, { ticker: ui.ticker, drawer: ui.drawer }))}
      />

      <div className="grid flex-1 gap-4 p-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <aside aria-label="Screen definition" className="lg:sticky lg:top-24 lg:max-h-[calc(100vh-8rem)] lg:self-start lg:overflow-y-auto lg:pr-1">
          <FilterPanel
            screen={screen}
            metrics={metrics}
            sectors={(sectorsQ.data?.sectors ?? []).map((s) => s.sector)}
            steps={steps}
            highlight={highlight}
            onUpdate={onUpdate}
            onRemove={onRemove}
            onPick={setPick}
          />
        </aside>

        <main className="min-w-0 space-y-4" aria-busy={result.isFetching}>
          <StatusBanner error={result.error ?? metricsQ.error ?? meta.error} keptStale={data !== undefined} />
          {brokenLink && (
            <div role="alert" className="rounded border border-caution/60 bg-caution/10 p-panel text-label">
              <p className="font-medium">This link&apos;s screen couldn&apos;t be read.</p>
              <p className="text-muted">The screener opened with an empty screen. The link is unchanged in the address bar; it may be cut off or from another app.</p>
            </div>
          )}

          <section aria-labelledby="sieve-h" className="space-y-2">
            <div className="flex items-center gap-2">
              <h2 id="sieve-h" className="text-section font-semibold text-ink-soft">
                Sieve
              </h2>
              <Tooltip
                tip={
                  <>
                    Each tray is what is left after that filter, in your order. <span className="text-caution">−k missing</span> counts companies
                    removed because the value is missing rather than failing the test. The binding filter removes the most. Click a tray to jump
                    to its filter.
                  </>
                }
              >
                <span className="text-meta text-muted" aria-label="How to read the sieve">
                  ⓘ
                </span>
              </Tooltip>
            </div>
            {data ? (
              <SieveBar steps={data.funnel} dimmed={stale || result.isFetching} onSelect={(s) => jumpToStep(s.index)} labelFor={labelFor} />
            ) : (
              <div className="h-16 animate-pulse rounded bg-dune" aria-hidden />
            )}
          </section>

          {data && data.warnings.length > 0 && (
            <ul className="space-y-1 text-meta text-caution">
              {data.warnings.map((w) => (
                <li key={w}>⚠ {w}</li>
              ))}
            </ul>
          )}

          {data ? (
            <div>
              {data.total === 0 ? (
                <div className={stale ? "opacity-50 transition-opacity duration-200" : "transition-opacity duration-200"}>
                  <EmptyResult funnel={data.funnel} labelFor={labelFor} />
                </div>
              ) : (
                <ResultsTable
                  pending={stale || result.isFetching}
                  rows={data.results}
                  badges={badges}
                  total={data.total}
                  screen={settled.screen}
                  columns={responseColumns(data, settled.screen)}
                  metrics={metrics}
                  selected={ticker}
                  freshTickers={glint.fresh}
                  onOpen={setTicker}
                  onOpenPage={(t) => router.push(companyHref(t, settled.screen))}
                  onSort={(col, numeric) => setScreen((s) => ({ ...s, sort: nextSort(s, col, numeric) }))}
                  actions={
                    <ColumnPicker
                      columns={userColumns(screen).slice(1)}
                      metrics={metrics}
                      ranked={Boolean(screen.rank)}
                      onChange={(cols) => setScreen((s) => setColumns(s, cols))}
                    />
                  }
                />
              )}
            </div>
          ) : result.isPending && !result.isError ? (
            <div className="space-y-1" role="status" aria-label="Loading results">
              {Array.from({ length: 8 }, (_, k) => (
                <div key={k} className="h-row animate-pulse rounded bg-dune" />
              ))}
            </div>
          ) : null}

          {data && <NearMisses items={data.near_misses} enabled={screen.near_misses} onToggle={(on) => setScreen((s) => ({ ...s, near_misses: on }))} metrics={metrics} onOpen={setTicker} labelFor={(m) => labelFor({ filter_path: m.failed_filter_path, label: m.failed_label })} />}
        </main>
      </div>

      <CompanyDrawer ticker={ticker} screen={settled.screen} onClose={() => setTicker(null)} />
      <MetricPicker
        open={pick !== null}
        title={pick?.mode === "replace" ? "Change metric" : pick?.mode === "new_or" ? "Start an OR group" : "Add a filter"}
        metrics={metricsQ.data?.metrics ?? []}
        onPick={onPicked}
        onClose={() => setPick(null)}
      />
    </div>
  );
}

function EmptyResult({ funnel, labelFor }: { funnel: components["schemas"]["FunnelStep"][]; labelFor: (s: components["schemas"]["FunnelStep"]) => string }) {
  const binding = funnel.find((s) => s.binding);
  return (
    <div className="rounded-panel bg-paper p-panel text-label">
      <p className="font-medium">No companies pass.</p>
      {binding ? (
        <p className="text-muted">
          Loosen the binding filter: <span className="text-forest">{labelFor(binding)}</span> (removed {formatCount(binding.removed)}).
        </p>
      ) : (
        <p className="text-muted">The universe itself is empty. Widen it in the top bar.</p>
      )}
    </div>
  );
}

/** The full company page, carrying the screen so the page can show its screen check. */
function companyHref(ticker: string, screen: Screen): string {
  return `/company/${encodeURIComponent(ticker)}${screen.filters?.children?.length ? `?s=${encodeScreen(screen)}` : ""}`;
}
