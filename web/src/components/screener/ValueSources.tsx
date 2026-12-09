"use client";

import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { MetricValue } from "@/components/ui/MetricValue";
import { NullValue } from "@/components/ui/NullValue";
import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/types";
import type { MetricDefinition } from "@/lib/screen/types";
import { inputLines, type InputLine } from "./inputs";

type Company = components["schemas"]["CompanyResponse"];

/**
 * Value provenance in the drawer (WT-55, principle 2): for each figure the screen uses (or the key
 * figures), the inputs behind the stored value, each with its XBRL tag, period and accession, from
 * the explain route. Fetched when a figure is opened, once per build (the route recomputes the
 * company from the build's tables).
 */
export function ValueSources({ ticker, data, metrics, defs }: { ticker: string; data: Company; metrics: readonly string[]; defs: Map<string, MetricDefinition> }) {
  const shown = metrics.filter((id) => id in data.metrics && defs.has(id));
  if (shown.length === 0) return null;
  return (
    <section aria-labelledby="value-sources-h" className="space-y-2">
      <h3 id="value-sources-h" className="font-display text-section font-medium text-ink">
        Where the numbers come from
      </h3>
      <p className="max-w-prose text-meta text-muted">Open a figure to see each input: the XBRL tag, the period and the filing it was read from.</p>
      <ul className="divide-y divide-line border-y border-line">
        {shown.map((id) => (
          <FigureSources key={id} ticker={ticker} data={data} def={defs.get(id)!} defs={defs} />
        ))}
      </ul>
    </section>
  );
}

function FigureSources({ ticker, data, def, defs }: { ticker: string; data: Company; def: MetricDefinition; defs: Map<string, MetricDefinition> }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const cell = data.metrics[def.id];
  const explain = useQuery({
    queryKey: ["explain", data.build_id, ticker, def.id],
    queryFn: () => unwrap(api.GET("/api/companies/{ticker}/metrics/{metric}/explain", { params: { path: { ticker, metric: def.id } } })),
    enabled: open,
    staleTime: Infinity,
  });
  return (
    <li data-sources={def.id}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-baseline gap-2 rounded-control px-cell py-1.5 text-left text-label text-ink-soft hover:text-ink"
      >
        <Icon name="chevron-right" className={`transition-transform duration-150 ${open ? "rotate-90" : ""}`} />
        <span className="min-w-0 flex-1">{def.name}</span>
        <span className="num text-cell text-ink">
          <MetricValue def={def} value={cell?.value} note={cell?.note} />
        </span>
      </button>
      <div id={panel} hidden={!open} className="px-cell pb-3">
        {!open ? null : explain.error ? (
          <p role="alert" className="text-meta text-neg">
            {explain.error.message}
          </p>
        ) : !explain.data ? (
          <p role="status" className="text-meta text-muted">
            Reading the inputs…
          </p>
        ) : explain.data.inputs === null ? (
          <p className="text-meta text-ink-soft">
            <span className="font-medium">No inputs to show.</span> {explain.data.inputs_note?.message ?? "The API gave no reason."}
          </p>
        ) : explain.data.inputs.length === 0 ? (
          <p className="text-meta text-ink-soft">This figure has no inputs to list.</p>
        ) : (
          <InputList lines={inputLines(explain.data.inputs, defs, data.sources)} />
        )}
      </div>
    </li>
  );
}

function InputList({ lines }: { lines: InputLine[] }) {
  return (
    <ol className="space-y-2">
      {lines.map((l, k) => (
        <li key={k} className="rounded-control bg-well px-3 py-2 text-meta">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="font-code text-ink">{l.label}</span>
            <span className="num font-medium text-ink">{l.value ?? <NullValue note={l.note} fallbackReason="No value for this period." />}</span>
          </div>
          <dl className="mt-1 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-muted">
            {l.period && (
              <>
                <dt>Period</dt>
                <dd className="num text-ink-soft">{l.period}</dd>
              </>
            )}
            <dt>Source</dt>
            <dd className="text-ink-soft">{l.source}</dd>
            {l.tag && (
              <>
                <dt>Tag</dt>
                <dd className="font-code break-all text-ink-soft">{l.tag}</dd>
              </>
            )}
            {l.accession && (
              <>
                <dt>Filing</dt>
                <dd className="font-code">
                  {l.href ? (
                    <a href={l.href} target="_blank" rel="noreferrer noopener" className="text-brand underline underline-offset-2">
                      {l.accession}
                      <span className="sr-only"> (opens SEC EDGAR in a new tab)</span>
                    </a>
                  ) : (
                    <span className="text-ink-soft">{l.accession}</span>
                  )}
                </dd>
              </>
            )}
            {l.value !== null && l.note && (
              <>
                <dt>Note</dt>
                <dd className="text-ink-soft">{l.note.message}</dd>
              </>
            )}
          </dl>
        </li>
      ))}
    </ol>
  );
}
