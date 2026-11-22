"use client";

import type { ReactNode } from "react";
import { IconButton } from "@/components/ui/Button";
import { Histogram } from "@/components/ui/Histogram";
import { Tooltip } from "@/components/ui/Tooltip";
import { useDistribution } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { formatCount, formatValue, type Unit } from "@/lib/format";
import { plainText, UNIT_LABEL } from "@/lib/labels";
import { allowedComparators, CMP_LABEL, FILTER_FIELDS, isComplete, unitOf, valueKind, vsMedianUnit, withComparator } from "@/lib/screen/filters";
import type { Condition, MetricDefinition, Sector } from "@/lib/screen/types";
import { UnitInput } from "./UnitInput";

type FunnelStep = components["schemas"]["FunnelStep"];

const SELECT = "h-ctl rounded-control border border-line-strong bg-paper px-1.5 text-label";

/** One condition: metric, comparator, unit-aware value, missing policy, distribution. */
export function ConditionEditor({
  cond,
  metrics,
  sectors,
  step,
  onChange,
  onRemove,
  onChangeMetric,
  compact = false,
}: {
  cond: Condition;
  metrics: Map<string, MetricDefinition>;
  sectors: Sector[];
  /** This filter's sieve step, when it is a top-level filter that ran. */
  step?: FunnelStep;
  onChange: (c: Condition) => void;
  onRemove: () => void;
  onChangeMetric: () => void;
  /** Inside an OR group: no histogram, tighter layout. */
  compact?: boolean;
}) {
  const def = metrics.get(cond.metric);
  const unit = unitOf(cond.metric, metrics);
  const name = def?.name ?? FILTER_FIELDS[cond.metric]?.name ?? cond.metric;
  const kind = valueKind(cond.cmp, unit);
  const complete = isComplete(cond, unit);
  const set = (patch: Partial<Condition>) => onChange({ ...cond, ...patch });

  return (
    <div className="space-y-2">
      <div className="flex items-start justify-between gap-2">
        <Tooltip tip={def ? `${plainText(def.definition)} · ${def.basis.toUpperCase()} · ${UNIT_LABEL[def.unit]}` : "Glint sector (from the SIC code)"} side="bottom">
          <button
            type="button"
            onClick={onChangeMetric}
            className="text-left text-label font-medium underline decoration-line-strong decoration-dotted underline-offset-4 hover:decoration-forest"
            aria-label={`Metric: ${name}. Change metric`}
          >
            {name}
          </button>
        </Tooltip>
        <IconButton label={`Remove filter: ${name}`} onClick={onRemove}>
          <span aria-hidden>✕</span>
        </IconButton>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <select
          aria-label={`Comparator for ${name}`}
          value={cond.cmp}
          onChange={(e) => onChange(withComparator(cond, e.target.value as Condition["cmp"], unit))}
          className={SELECT}
        >
          {allowedComparators(unit).map((c) => (
            <option key={c} value={c}>
              {CMP_LABEL[c]}
            </option>
          ))}
        </select>
        <ValueFields cond={cond} unit={unit} kind={kind} name={name} sectors={sectors} set={set} />
      </div>

      {kind !== "none" && (
        <label className="flex items-center gap-2 text-meta text-muted">
          <input
            type="checkbox"
            checked={cond.missing === "pass"}
            onChange={(e) => set({ missing: e.target.checked ? "pass" : "fail" })}
            className="accent-forest"
          />
          Missing values pass
        </label>
      )}

      {!compact && def && (kind === "number" || kind === "range") && (
        <DistributionPanel metric={def} cond={cond} caption={<StepCaption step={step} complete={complete} inGroup={compact} hint={incompleteHint(cond, kind)} />} />
      )}
      {(compact || !(def && (kind === "number" || kind === "range"))) && <StepCaption step={step} complete={complete} inGroup={compact} hint={incompleteHint(cond, kind)} />}
    </div>
  );
}

function ValueFields({
  cond,
  unit,
  kind,
  name,
  sectors,
  set,
}: {
  cond: Condition;
  unit: Unit;
  kind: ReturnType<typeof valueKind>;
  name: string;
  sectors: Sector[];
  set: (p: Partial<Condition>) => void;
}) {
  const num = (v: unknown) => (typeof v === "number" ? v : null);
  switch (kind) {
    case "none":
      return null;
    case "number":
      return <UnitInput unit={unit} value={num(cond.value)} onCommit={(v) => set({ value: v })} label={`${name} threshold`} />;
    case "range": {
      const [lo, hi] = Array.isArray(cond.value) ? cond.value : [null, null];
      const both = (a: number | null, b: number | null) => set({ value: a === null && b === null ? null : [a as number, b as number] });
      return (
        <>
          <UnitInput unit={unit} value={num(lo)} onCommit={(v) => both(v, num(hi))} label={`${name} lower bound`} />
          <span className="text-meta text-muted">and</span>
          <UnitInput unit={unit} value={num(hi)} onCommit={(v) => both(num(lo), v)} label={`${name} upper bound`} />
        </>
      );
    }
    case "percentile":
      return (
        <>
          <UnitInput unit="frac" value={num(cond.value)} onCommit={(v) => set({ value: v })} label={`${name} percentile`} />
          <select aria-label="Percentile within" value={cond.within ?? "universe"} onChange={(e) => set({ within: e.target.value as "universe" | "sector" })} className={SELECT}>
            <option value="universe">of universe</option>
            <option value="sector">of its sector</option>
          </select>
        </>
      );
    case "vs_median": {
      const u = vsMedianUnit(unit);
      return (
        <>
          <UnitInput unit={u} value={num(cond.value)} onCommit={(v) => set({ value: v })} label={`${name} versus sector median`} />
        </>
      );
    }
    case "bool":
      return (
        <select aria-label={`${name} value`} value={String(cond.value ?? true)} onChange={(e) => set({ value: e.target.value === "true" })} className={SELECT}>
          <option value="true">Yes</option>
          <option value="false">No</option>
        </select>
      );
    case "category":
      if (cond.cmp === "in") {
        const chosen = Array.isArray(cond.value) ? (cond.value as string[]) : [];
        return (
          <fieldset className="w-full">
            <legend className="sr-only">{name} values</legend>
            <div className="flex flex-wrap gap-1">
              {sectors.map((s) => {
                const on = chosen.includes(s);
                return (
                  <label key={s} className={`cursor-pointer rounded-full border px-2 py-0.5 text-meta ${on ? "border-forest bg-forest/10 text-forest" : "border-line-strong text-muted"}`}>
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={on}
                      onChange={() => {
                        const next = on ? chosen.filter((x) => x !== s) : [...chosen, s];
                        set({ value: next.length > 0 ? next : null });
                      }}
                    />
                    {s}
                  </label>
                );
              })}
            </div>
          </fieldset>
        );
      }
      return (
        <select aria-label={`${name} value`} value={typeof cond.value === "string" ? cond.value : ""} onChange={(e) => set({ value: e.target.value || null })} className={SELECT}>
          <option value="">Choose…</option>
          {sectors.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      );
  }
}

/** Why a value the user typed can't run yet, when there's a more specific reason than "empty". */
function incompleteHint(cond: Condition, kind: ReturnType<typeof valueKind>): string | null {
  const v = cond.value;
  if (kind === "percentile" && typeof v === "number" && (v < 0 || v > 1)) return "Enter a percentile from 0 to 100.";
  if (kind === "range" && Array.isArray(v) && typeof v[0] === "number" && typeof v[1] === "number" && v[0] > v[1]) return "The lower bound is above the upper bound.";
  return null;
}

function StepCaption({ step, complete, inGroup, hint }: { step?: FunnelStep; complete: boolean; inGroup: boolean; hint: string | null }) {
  if (!complete) return <p className="text-meta text-caution">{hint ?? "Enter a value to apply this filter."}</p>;
  if (!step) return <p className="text-meta text-muted">{inGroup ? "Counted with its group." : "Updating…"}</p>;
  return (
    <p className="num text-meta text-muted">
      {formatCount(step.remaining)} kept · {formatCount(step.removed)} removed
      {step.removed_missing > 0 && <span className="text-caution"> ({formatCount(step.removed_missing)} for missing data)</span>}
    </p>
  );
}

function DistributionPanel({ metric, cond, caption }: { metric: MetricDefinition; cond: Condition; caption: ReactNode }) {
  const dist = useDistribution(metric.id);
  const v = cond.value;
  let markers: number[] = [];
  let pass: { min?: number; max?: number } | null = null;
  if (typeof v === "number") {
    markers = [v];
    pass = cond.cmp === "gte" || cond.cmp === "gt" ? { min: v } : { max: v };
  } else if (Array.isArray(v) && typeof v[0] === "number" && typeof v[1] === "number") {
    markers = [v[0], v[1]];
    pass = { min: v[0], max: v[1] };
  }
  if (dist.error) return <div className="space-y-1">{caption}<p className="text-meta text-muted">Distribution unavailable.</p></div>;
  if (!dist.data) return <div className="h-12 animate-pulse rounded bg-dune" role="status" aria-label="Loading distribution" />;
  const d = dist.data;
  const median = d.percentiles.p50;
  return (
    <div className="space-y-1">
      <Histogram
        bins={d.bins}
        markers={markers}
        pass={pass}
        unit={metric.unit}
        label={`${metric.name} distribution across the build${markers.length ? `, threshold at ${markers.map((m) => formatValue(metric.unit, m)).join(" and ")}` : ""}`}
        caption={caption}
      />
      <p className="num text-meta text-muted">
        {formatCount(d.count)} with a value · {formatCount(d.null_count)} missing
        {median !== undefined && ` · median ${formatValue(metric.unit, median)}`}
      </p>
    </div>
  );
}

