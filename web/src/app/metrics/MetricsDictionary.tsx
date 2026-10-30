"use client";

import { useEffect, useMemo, useState } from "react";
import { StatusBanner } from "@/components/screener/StatusBanner";
import { Badge } from "@/components/ui/Chip";
import { useMetrics } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount } from "@/lib/format";
import { BASIS_LABEL, BETTER_LABEL, CATEGORY_LABEL, SCOPE_LABEL, TIER_LABEL, UNIT_LABEL } from "@/lib/labels";
import type { MetricDefinition } from "@/lib/screen/types";

type Category = components["schemas"]["Category"];

/**
 * Metric dictionary (SPEC §3.1), generated from the registry the API serves: search, category
 * tabs, and for each metric its definition, unit, basis, direction, tier, inputs and where it
 * isn't meaningful. Every entry has an anchor (#roic) so other pages can link to it.
 */
export function MetricsDictionary() {
  const metrics = useMetrics();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState<Category | "all">("all");

  const all = useMemo(() => metrics.data?.metrics ?? [], [metrics.data]);

  // #anchor links: entries render after the fetch (so the browser's own scroll finds nothing),
  // and a hash change while a tab or search hides the entry should still land on it.
  const [target, setTarget] = useState<string | null>(null);
  useEffect(() => {
    const onHash = () => {
      setQ("");
      setCat("all");
      setTarget(decodeURIComponent(window.location.hash.slice(1)) || null);
    };
    onHash();
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    if (!target || all.length === 0) return;
    document.getElementById(target)?.scrollIntoView({ block: "start" });
  }, [target, all.length]);
  const cats = useMemo(() => [...new Set(all.map((m) => m.category))], [all]);
  const needle = q.trim().toLowerCase();
  const shown = all.filter(
    (m) =>
      (cat === "all" || m.category === cat) &&
      (!needle || m.name.toLowerCase().includes(needle) || m.id.includes(needle) || m.definition.toLowerCase().includes(needle) || m.inputs.some((i) => i.includes(needle))),
  );

  return (
    <main className="mx-auto max-w-5xl space-y-4 px-4 py-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">Metric dictionary</h1>
        <p className="text-sm text-muted">
          Every metric Glint computes, with its formula, inputs, basis and unit. Glint computes all of them from SEC filings (and, where
          marked, a market price). It never imports vendor ratios.
        </p>
      </header>

      <StatusBanner error={metrics.error} />

      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Search metrics"
          placeholder="Search by name, id, formula or input…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="h-ctl w-72 max-w-full rounded border border-line-strong bg-bg px-2.5 text-sm focus:border-accent"
        />
        <p className="num text-xs text-muted" aria-live="polite">
          {formatCount(shown.length)} of {formatCount(all.length)}
        </p>
      </div>

      <div role="tablist" aria-label="Categories" className="flex flex-wrap gap-1 border-b border-line pb-2">
        {(["all", ...cats] as const).map((c) => (
          <button
            key={c}
            type="button"
            role="tab"
            aria-selected={cat === c}
            aria-controls="metric-list"
            onClick={() => setCat(c)}
            className={`h-7 rounded px-2.5 text-sm ${cat === c ? "bg-surface-2 text-text" : "text-muted hover:text-text"}`}
          >
            {c === "all" ? "All" : CATEGORY_LABEL[c]}
          </button>
        ))}
      </div>

      {metrics.isPending ? (
        <div className="space-y-2" role="status" aria-label="Loading metrics">
          {Array.from({ length: 6 }, (_, k) => (
            <div key={k} className="h-20 animate-pulse rounded bg-surface-2" />
          ))}
        </div>
      ) : (
        <div id="metric-list" role="tabpanel" className="space-y-3">
          {shown.length === 0 && all.length > 0 && <p className="text-sm text-muted">No metric matches “{q}”.</p>}
          {shown.map((m) => (
            <MetricEntry key={m.id} m={m} />
          ))}
        </div>
      )}
    </main>
  );
}

function MetricEntry({ m }: { m: MetricDefinition }) {
  const notes = Object.entries(m.applicability?.notes ?? {});
  const nm = m.applicability?.not_meaningful ?? [];
  return (
    <article id={m.id} aria-labelledby={`${m.id}-h`} className="scroll-mt-28 space-y-2 rounded border border-line bg-surface p-panel">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id={`${m.id}-h`} className="text-base font-semibold">
          <a href={`#${m.id}`} className="hover:underline">
            {m.name}
          </a>
        </h2>
        <code className="font-mono text-xs text-muted">{m.id}</code>
        <span className="text-xs text-muted">{CATEGORY_LABEL[m.category]}</span>
        <span className="ml-auto flex gap-1">
          <Badge>{m.priority}</Badge>
          {m.status !== "live" && (
            <Badge tone="warn" title="Defined but not computed in real builds yet">
              planned
            </Badge>
          )}
        </span>
      </div>
      <p className="font-mono text-sm">{m.definition}</p>
      <dl className="grid gap-x-6 gap-y-0.5 text-xs sm:grid-cols-[max-content_1fr_max-content_1fr]">
        <dt className="text-muted">Unit</dt>
        <dd>{UNIT_LABEL[m.unit]}</dd>
        <dt className="text-muted">Basis</dt>
        <dd>{BASIS_LABEL[m.basis]}</dd>
        <dt className="text-muted">Direction</dt>
        <dd>{BETTER_LABEL[m.better]}</dd>
        <dt className="text-muted">Source</dt>
        <dd>{TIER_LABEL[m.tier]}</dd>
      </dl>
      {m.inputs.length > 0 && (
        <p className="text-xs">
          <span className="text-muted">Inputs: </span>
          {m.inputs.map((i, k) => (
            <span key={i}>
              {k > 0 && ", "}
              <code className="font-mono">{i}</code>
            </span>
          ))}
        </p>
      )}
      {(nm.length > 0 || notes.length > 0) && (
        <div className="space-y-1 rounded bg-surface-2 p-2 text-xs">
          {nm.length > 0 && (
            <p>
              <span className="font-medium">Not meaningful (n/m) for: </span>
              {nm.map((s) => SCOPE_LABEL[s]).join(", ")}
            </p>
          )}
          {notes.map(([scope, text]) => (
            <p key={scope}>
              <span className="font-medium">{SCOPE_LABEL[scope as keyof typeof SCOPE_LABEL] ?? scope}: </span>
              <span className="text-muted">{text}</span>
            </p>
          ))}
        </div>
      )}
    </article>
  );
}
