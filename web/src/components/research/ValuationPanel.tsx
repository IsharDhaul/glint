"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { NullValue } from "@/components/ui/NullValue";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton } from "@/components/ui/Skeleton";
import { Slider } from "@/components/ui/Slider";
import { ErrorState } from "@/components/ui/States";
import { DateText, Id, Num } from "@/components/ui/Type";
import { ApiError } from "@/lib/api/client";
import { useMetrics } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import { createDebouncer } from "@/lib/debounce";
import { formatCount, formatDate, formatFrac, formatMetric, formatPercentile, formatPrice, formatUsd } from "@/lib/format";
import { bounds, type Choice, defaultsOf, FIELDS, HINT, LABEL, rangeText, sameChoice, setField, slidersCanHelp, STEP, valueText } from "@/lib/valuation";
import { useChosenDcf, useComps, useDcfConfig, useDefaultDcf } from "./useValuation";

type S = components["schemas"];
/** How long the sliders must be still before the server is asked (each answer is stored). */
const QUIET_MS = 400;

const INPUT_LABEL: Record<string, string> = { fcf_ttm: "Free cash flow, trailing twelve months", net_debt: "Net debt", diluted_shares: "Diluted shares", price: "Price (tier 2: market data)" };

/** An input's value in its own unit: dollars, a share count (not currency), a price. */
function inputValue(i: S["ValuationInput"]): string | null {
  if (i.value === null) return null;
  if (i.name === "diluted_shares") return formatCount(i.value);
  if (i.name === "price") return formatPrice(i.value);
  return formatUsd(i.value);
}

/**
 * "Try your own assumptions" (HANDOFF.md §5, valuation sliders; WT-53 step 1). The server computes
 * every value: the sliders only choose assumptions, inside the ranges the server's config allows,
 * and the answer comes back with its inputs and their sources. The default case is a read; a
 * chosen case is asked once the sliders have been still for a moment (the server stores each one,
 * with who chose it). A slider value is the person's choice and is drawn as one, never as a fact.
 */
export function ValuationPanel({ ticker }: { ticker: string }) {
  const cfg = useDcfConfig();
  const base = useDefaultDcf(ticker);
  const comps = useComps(ticker);
  const metrics = useMetrics();

  const config = cfg.data;
  const defaults = useMemo(() => (config ? defaultsOf(config) : null), [config]);
  const [choice, setChoice] = useState<Choice | null>(null); // null: the defaults
  const [asked, setAsked] = useState<Choice | null>(null); // what the server was last asked, once still
  const live = choice ?? defaults;
  const debouncer = useRef(createDebouncer<Choice | null>(QUIET_MS, setAsked));
  useEffect(() => {
    const d = debouncer.current;
    return () => d.cancel();
  }, []);

  const isDefault = !live || !defaults || sameChoice(live, defaults);
  const askedChoice = asked && defaults && !sameChoice(asked, defaults) ? asked : null;
  const chosen = useChosenDcf(ticker, askedChoice);
  // The last answer stays on screen until a new one arrives (or the server refuses): the panel
  // never drops back to a skeleton once it has shown a result, which would unmount the sliders
  // and take keyboard focus with them. Adjusting state during render is React's own pattern for this.
  const fresh: S["DcfResponse"] | undefined = askedChoice ? chosen.data : base.data;
  const [shown, setShown] = useState<S["DcfResponse"]>();
  if (fresh && fresh !== shown) setShown(fresh);
  const response = shown ?? fresh;
  // Answers lag the sliders: while the sliders are ahead of what was asked, or an answer is on its way, say so.
  const settled = !live || (askedChoice ? sameChoice(askedChoice, live) : isDefault);
  const waiting = !settled || (askedChoice !== null && chosen.isFetching);

  const move = (field: (typeof FIELDS)[number], v: number) => {
    if (!config || !live) return;
    const next = setField(live, field, v, config);
    setChoice(next);
    debouncer.current.push(next);
  };
  const reset = () => {
    setChoice(null);
    debouncer.current.flush(null);
  };

  const refused = chosen.error instanceof ApiError ? chosen.error.message : null;
  const help = response ? slidersCanHelp(response) : true;
  const defs = useMemo(() => new Map((metrics.data?.metrics ?? []).map((m) => [m.id, m])), [metrics.data]);

  return (
    <div data-valuation="" className="space-y-6 rounded-panel border border-line bg-paper p-5 shadow-card">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 id="valuation-try" className="font-display text-title font-medium text-ink">
            Try your own assumptions
          </h3>
          <Provenance kind="real" detail="a calculation on filed figures, run by the server" />
        </div>
        <p className="text-label text-ink-soft">
          A discounted cash flow values the business as the cash it can pay out. The sliders choose the assumptions; the value and the price-implied growth are computed by the server from the inputs below. They are your choices, not forecasts.
        </p>
      </div>

      {cfg.error || base.error ? (
        <ErrorState
          source="The valuation"
          detail={(base.error instanceof ApiError && base.error.status === 404 ? base.error.message : null) ?? "The rest of the report is unaffected."}
          onRetry={() => {
            void cfg.refetch();
            void base.refetch();
          }}
        />
      ) : !config || !live || !response ? (
        <div role="status" aria-label="Loading the valuation" className="space-y-3">
          <Skeleton shape="figure" width="40%" />
          <Skeleton shape="block" />
        </div>
      ) : (
        <>
          <Result r={response} waiting={waiting} refused={refused} />

          <fieldset className="space-y-4" aria-describedby="valuation-sliders-why" disabled={false}>
            <legend className="sr-only">Assumptions</legend>
            {!help && (
              <p id="valuation-sliders-why" role="note" className="rounded-control bg-well px-3 py-2 text-label text-ink-soft">
                Moving these can&apos;t change the answer: {response.result.note?.message ?? "this valuation is not meaningful"}
              </p>
            )}
            <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
              {FIELDS.map((f) => {
                const b = bounds(live, config)[f];
                const changed = defaults ? Math.abs(live[f] - defaults[f]) > 1e-9 : false;
                return (
                  <div key={f} className="space-y-1" data-slider={f}>
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-label font-semibold text-ink">{LABEL[f]}</span>
                      <span className={`num text-label font-semibold ${changed ? "text-hand-ink" : "text-ink"}`} data-testid={`value-${f}`}>
                        {valueText(f, live[f])}
                        {changed && <span className="ml-2 rounded-control border border-hand px-1.5 py-0.5 text-meta font-normal">your choice</span>}
                      </span>
                    </div>
                    <Slider label={LABEL[f]} value={live[f]} min={b.min} max={b.max} step={STEP[f]} valueText={valueText(f, live[f])} disabled={!help} onChange={(v) => move(f, v)} />
                    <p className="text-meta text-muted">
                      {HINT[f]}. Default <Num>{valueText(f, defaults?.[f] ?? live[f])}</Num>; allowed <Num>{rangeText(f, b)}</Num>.
                    </p>
                  </div>
                );
              })}
            </div>
            <Button onClick={reset} disabled={isDefault && !askedChoice}>
              Reset to defaults
            </Button>
          </fieldset>

          <Inputs inputs={response.inputs} />
        </>
      )}

      <Comps comps={comps} defs={defs} />
    </div>
  );
}

function Result({ r, waiting, refused }: { r: S["DcfResponse"]; waiting: boolean; refused: string | null }) {
  const { result: x, assumptions: a } = r;
  const price = r.inputs.find((i) => i.name === "price");
  const chosen = r.set_by !== "default";
  return (
    <div aria-live="polite" aria-busy={waiting} data-testid="dcf-result" className={`space-y-3 rounded-control bg-well p-4 transition-opacity duration-200 motion-reduce:transition-none ${waiting ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-meta">
        {chosen ? (
          <span data-testid="set-by" className="rounded-control border border-hand px-2 py-0.5 text-hand-ink">
            Your assumptions: a choice, not a fact
          </span>
        ) : (
          <span data-testid="set-by" className="text-muted">
            Default assumptions, set in config
          </span>
        )}
        <span className="text-muted">
          growth <Num>{formatFrac(a.growth)}</Num>, discount rate <Num>{formatFrac(a.discount_rate)}</Num>, terminal growth <Num>{formatFrac(a.terminal_growth)}</Num>, <Num>{formatCount(a.years ?? 0)}</Num> years
        </span>
        {waiting && <span className="text-muted">Asking the server…</span>}
      </div>
      {refused && (
        <p role="alert" className="text-label text-neg">
          The server refused these assumptions: {refused}
        </p>
      )}
      <div className="flex flex-wrap items-end gap-x-10 gap-y-3">
        <div>
          <p className="text-meta text-muted">Value per share</p>
          <p data-testid="dcf-value" className="num text-figure-xl font-semibold text-ink">
            {x.value_per_share !== null ? formatPrice(x.value_per_share) : <NullValue note={x.note} />}
          </p>
        </div>
        <div>
          <p className="text-meta text-muted">Price today (tier 2)</p>
          <p className="num text-figure-xl font-semibold text-ink">{price?.value != null ? formatPrice(price.value) : <NullValue note={price?.note} />}</p>
        </div>
        <div>
          <p className="text-meta text-muted">Growth the price implies</p>
          <p data-testid="dcf-implied" className="num text-figure-xl font-semibold text-ink">
            {x.implied_growth !== null ? `${formatFrac(x.implied_growth)} a year` : <NullValue note={x.note} fallbackReason="No growth rate gets to today's price" />}
          </p>
        </div>
        <div>
          <p className="text-meta text-muted">Terminal value&apos;s share</p>
          <p className="num text-figure-xl font-semibold text-ink">{x.terminal_share !== null ? formatFrac(x.terminal_share) : <NullValue note={x.note} />}</p>
        </div>
      </div>
      {x.note && (
        <p role="note" data-testid="dcf-note" className="text-label text-ink-soft">
          {x.value_per_share === null && <span className="mr-1 font-semibold text-ink">{x.note.code === "NEGATIVE_DENOMINATOR" || x.note.code === "NOT_APPLICABLE_SECTOR" || x.note.code === "FOREIGN_PRICE_BASIS" ? "Not meaningful:" : "Missing:"}</span>}
          {x.note.message}
        </p>
      )}
      <p className="text-meta text-muted">
        Calculated by the server on the inputs below{r.build_id ? <>, build <Id>{r.build_id}</Id></> : null}. The price-implied growth is the yearly growth that makes this DCF equal today&apos;s price, holding the other assumptions.
      </p>
    </div>
  );
}

function Inputs({ inputs }: { inputs: S["ValuationInput"][] }) {
  return (
    <section aria-labelledby="valuation-inputs-h" className="space-y-2">
      <h4 id="valuation-inputs-h" className="text-label font-semibold text-ink">
        Inputs and where they come from
      </h4>
      <ul className="divide-y divide-line border-y border-line">
        {inputs.map((i) => (
          <li key={i.name} data-input={i.name} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-2">
            <span className="text-label text-ink-soft">{INPUT_LABEL[i.name] ?? i.name}</span>
            <span className="num text-label font-semibold text-ink">{inputValue(i) ?? <NullValue note={i.note} />}</span>
            <span className="col-span-2 text-meta text-muted">
              {i.source}
              {i.period_end && (
                <>
                  , <DateText iso={i.period_end}>{formatDate(i.period_end)}</DateText>
                </>
              )}
              {i.accession && (
                <>
                  , accession <Id>{i.accession}</Id>
                </>
              )}
              {i.note && <> · {i.note.message}</>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Comps({ comps, defs }: { comps: ReturnType<typeof useComps>; defs: ReadonlyMap<string, { id: string; name: string; unit: S["Unit"] }> }) {
  if (comps.error) {
    return <ErrorState source="The peer comparison" detail={comps.error instanceof ApiError && comps.error.status === 404 ? comps.error.message : "The DCF above is unaffected."} onRetry={() => void comps.refetch()} />;
  }
  const c = comps.data;
  if (!c) return <Skeleton shape="block" />;
  return (
    <section aria-labelledby="valuation-comps-h" className="space-y-2">
      <h4 id="valuation-comps-h" className="text-label font-semibold text-ink">
        Against its peers
      </h4>
      <p className="text-meta text-muted">
        {c.peer_rule}.{c.fallback && <> {c.fallback.message}.</>}
      </p>
      <table className="w-full text-label">
        <caption className="sr-only">Valuation multiples: this company, the peer median and the company&apos;s percentile among peers</caption>
        <thead>
          <tr className="border-b border-line text-left text-meta text-muted">
            <th scope="col" className="py-1.5 pr-2 font-normal">
              Multiple
            </th>
            <th scope="col" className="py-1.5 pr-2 text-right font-normal">
              Company
            </th>
            <th scope="col" className="py-1.5 pr-2 text-right font-normal">
              Peer median
            </th>
            <th scope="col" className="py-1.5 text-right font-normal">
              Percentile
            </th>
          </tr>
        </thead>
        <tbody>
          {c.metrics.map((m) => {
            const def = defs.get(m.metric_id);
            const fmt = (v: number | null) => (v === null ? null : def ? formatMetric(def, v) : String(v));
            return (
              <tr key={m.metric_id} className="border-b border-line">
                <th scope="row" className="py-1.5 pr-2 text-left font-normal text-ink-soft">
                  {def?.name ?? m.metric_id.replaceAll("_", " ")}
                </th>
                <td className="num py-1.5 pr-2 text-right font-semibold text-ink">{fmt(m.company_value) ?? <NullValue note={m.note} />}</td>
                <td className="num py-1.5 pr-2 text-right text-ink">{fmt(m.median) ?? <NullValue note={m.note} />}</td>
                <td className="num py-1.5 text-right text-ink">{m.percentile !== null ? formatPercentile(m.percentile) : <NullValue note={m.note} />}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-meta text-muted">Peers with an extreme value are listed but left out of that multiple&apos;s median. Percentile is the share of peers below the company.</p>
    </section>
  );
}
