"use client";

import { useState, type ReactNode } from "react";
import { DensityToggle, ThemeToggle } from "@/components/PrefsToggles";
import { Button, IconButton } from "@/components/ui/Button";
import { Badge, Chip } from "@/components/ui/Chip";
import { Drawer } from "@/components/ui/Drawer";
import { Histogram, type HistogramBin } from "@/components/ui/Histogram";
import { MetricValue } from "@/components/ui/MetricValue";
import { SieveBar, type FunnelStep } from "@/components/ui/SieveBar";
import { Tooltip } from "@/components/ui/Tooltip";
import { formatCount, formatValue, type Unit } from "@/lib/format";
import type { CellNote } from "@/lib/notes";

// Hand-written samples in storage units, rendered through format.ts like real data.
// Tickers start with SYN and names are obviously fake (SPEC §3.3 mock rules).

const STEPS: FunnelStep[] = [
  { index: 0, label: "Universe", filter_path: null, remaining: 4812, removed: 0, removed_missing: 0, binding: false },
  { index: 1, label: `ROIC ≥ ${formatValue("frac", 0.15)}`, filter_path: ["filters", 0], remaining: 1104, removed: 3708, removed_missing: 412, binding: true },
  { index: 2, label: `FCF yield ≥ ${formatValue("frac", 0.05)}`, filter_path: ["filters", 1], remaining: 287, removed: 817, removed_missing: 96, binding: false },
  { index: 3, label: `ND/EBITDA ≤ ${formatValue("x", 2)}`, filter_path: ["filters", 2], remaining: 164, removed: 123, removed_missing: 0, binding: false },
  { index: 4, label: "Rev growth OR Δ margin", filter_path: ["filters", 3], remaining: 58, removed: 106, removed_missing: 31, binding: false },
];

const BINS: HistogramBin[] = [3, 9, 21, 48, 96, 170, 260, 340, 390, 360, 300, 230, 170, 120, 84, 56, 38, 24, 14, 8].map(
  (count, i) => ({ lo: -0.2 + i * 0.03, hi: -0.2 + (i + 1) * 0.03, count }),
);

type ColKey = "market_cap" | "roic" | "fcf_yield" | "pe_ttm" | "operating_margin_change_yoy";
type Cell = { v: number | null; note?: CellNote };

type Row = {
  ticker: string;
  name: string;
  sector: string;
  cells: Record<ColKey, Cell>;
  flags: number;
  coverage: number;
  fresh?: boolean;
};

const n = (v: number): Cell => ({ v });
const nul = (code: CellNote["code"], message: string): Cell => ({ v: null, note: { code, message } });

const ROWS: Row[] = [
  { ticker: "SYNA", name: "Synthetic Alpha Holdings", sector: "Technology", flags: 0, coverage: 1,
    cells: { market_cap: n(12.4e9), roic: n(0.312), fcf_yield: n(0.061), pe_ttm: n(18.4), operating_margin_change_yoy: n(0.023) } },
  { ticker: "SYNB", name: "Synthetic Beta Industrial", sector: "Industrials", flags: 2, coverage: 0.92, fresh: true,
    cells: { market_cap: n(3.1e9), roic: { v: 0.228, note: { code: "ASSUMED_TAX_RATE", message: "No income tax line; used 21%." } }, fcf_yield: n(0.074), pe_ttm: n(14.2), operating_margin_change_yoy: n(-0.011) } },
  { ticker: "SYNC", name: "Synthetic Gamma Bancorp", sector: "Banks", flags: 0, coverage: 0.71,
    cells: { market_cap: n(842e6), roic: nul("NOT_APPLICABLE_SECTOR", "ROIC isn't meaningful for banks (§4.5)."), fcf_yield: n(0.09), pe_ttm: n(9.8), operating_margin_change_yoy: nul("NOT_APPLICABLE_SECTOR", "Operating margin isn't defined for banks.") } },
  { ticker: "SYND", name: "Synthetic Delta Therapeutics", sector: "Health Care", flags: 1, coverage: 0.88,
    cells: { market_cap: n(1.96e9), roic: n(0.175), fcf_yield: n(0.052), pe_ttm: nul("NEGATIVE_DENOMINATOR", "Net income (TTM) is negative."), operating_margin_change_yoy: n(0.068) } },
  { ticker: "SYNE", name: "Synthetic Epsilon Retail", sector: "Consumer Discretionary", flags: 3, coverage: 0.64,
    cells: { market_cap: n(512e6), roic: n(0.159), fcf_yield: nul("MISSING_INPUT", "PaymentsToAcquirePropertyPlantAndEquipment not tagged."), pe_ttm: n(11), operating_margin_change_yoy: nul("INSUFFICIENT_HISTORY", "Fewer than 8 quarters filed.") } },
];

const COLUMNS: { key: ColKey; unit: Unit; label: string; def: string }[] = [
  { key: "market_cap", unit: "usd", label: "Mkt cap", def: "Price × shares outstanding, all classes. Price tier · close of sample date · usd" },
  { key: "roic", unit: "frac", label: "ROIC", def: "NOPAT / avg invested capital · TTM · frac" },
  { key: "fcf_yield", unit: "frac", label: "FCF yld", def: "(CFO − capex) TTM / market cap · frac" },
  { key: "pe_ttm", unit: "x", label: "P/E", def: "market_cap / net_income_ttm. n/m if NI ≤ 0 · x" },
  { key: "operating_margin_change_yoy", unit: "pp", label: "Op margin Δ", def: "Operating margin TTM minus a year earlier · pp" },
];

function CellView({ col, cell }: { col: (typeof COLUMNS)[number]; cell: Cell }) {
  return <MetricValue def={{ id: col.key, unit: col.unit }} value={cell.v} note={cell.note} />;
}

const NEAR_MISSES: { ticker: string; filter: string; unit: Unit; value: number; cmp: string; threshold: number }[] = [
  { ticker: "SYNF", filter: "FCF yield", unit: "frac", value: 0.048, cmp: "≥", threshold: 0.05 },
  { ticker: "SYNG", filter: "ROIC", unit: "frac", value: 0.146, cmp: "≥", threshold: 0.15 },
  { ticker: "SYNH", filter: "ND/EBITDA", unit: "x", value: 2.2, cmp: "≤", threshold: 2 },
];

function Section({ title, children, note }: { title: string; children: ReactNode; note?: string }) {
  return (
    <section className="space-y-3" aria-labelledby={`ks-${title}`}>
      <div className="flex items-baseline gap-3 border-b border-line pb-1">
        <h2 id={`ks-${title}`} className="text-xs font-semibold tracking-widest text-muted uppercase">
          {title}
        </h2>
        {note && <p className="text-xs text-muted">{note}</p>}
      </div>
      {children}
    </section>
  );
}

const SWATCHES = [
  ["bg", "bg-bg"], ["surface", "bg-surface"], ["surface-2", "bg-surface-2"], ["line", "bg-line"],
  ["line-strong", "bg-line-strong"], ["text", "bg-text"], ["muted", "bg-muted"], ["accent", "bg-accent"],
  ["accent-2", "bg-accent-2"], ["pos", "bg-pos"], ["neg", "bg-neg"], ["warn", "bg-warn"],
] as const;

export function KitchenSink() {
  const [drawerRow, setDrawerRow] = useState<Row | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [universe, setUniverse] = useState(["US", "NYSE + Nasdaq", "ex-SPAC/funds", `≥ ${formatValue("usd", 300e6)}`, `≥ ${formatValue("usd", 1e6)}/day`]);

  return (
    <div className="min-h-screen">
      {/* Top bar, as on the screener */}
      <header className="sticky top-banner z-20 border-b border-line bg-surface/95 backdrop-blur">
        <div className="flex flex-wrap items-center gap-2 px-4 py-2">
          <span className="mr-2 flex items-center gap-1.5 text-sm font-bold tracking-[0.2em] text-accent">
            <span aria-hidden>◆</span> GLINT
          </span>
          <div className="flex flex-wrap items-center gap-1" aria-label="Universe">
            {universe.map((u) => (
              <Chip key={u} onRemove={() => setUniverse((xs) => xs.filter((x) => x !== u))} removeLabel={`Remove universe rule ${u}`}>
                {u}
              </Chip>
            ))}
            <Chip tone="warn">412 excluded ▾</Chip>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-1">
            <Button>Presets ▾</Button>
            <IconButton label="Export CSV">⤓</IconButton>
            <IconButton label="Copy share link">🔗</IconButton>
            <ThemeToggle />
            <DensityToggle />
          </div>
        </div>
        <p className="border-t border-line px-4 py-1 text-[11px] text-muted">
          Fundamentals: SEC bulk file of 2026-01-02 03:00 ET · Prices: close of 2026-01-01 · Build{" "}
          <span className="font-mono">synthetic</span>
        </p>
      </header>

      <main className="mx-auto max-w-7xl space-y-10 px-4 py-6">
        <div>
          <h1 className="text-2xl font-semibold">Kitchen sink</h1>
          <p className="text-sm text-muted">
            WT-05 design pass. Every value is a hand-written sample. Toggle theme and density in the top bar.
          </p>
        </div>

        <Section title="Tokens" note="Components use only these. Text tokens meet 4.5:1 on bg, surface and surface-2.">
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-12">
            {SWATCHES.map(([name, cls]) => (
              <div key={name} className="space-y-1">
                <div className={`h-10 rounded border border-line ${cls}`} />
                <div className="font-mono text-[11px] text-muted">{name}</div>
              </div>
            ))}
          </div>
        </Section>

        <Section title="Type">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1">
              <p className="text-2xl font-semibold">Geist Sans — Quality compounders</p>
              <p className="text-base">Body: companies that pass the universe and every filter.</p>
              <p className="text-sm text-muted">Secondary: {formatCount(58)} of {formatCount(4812)} remain after 4 filters.</p>
              <p className="num text-sm">Tabular: {[1104, 287, 164, 58].map(formatCount).join(" · ")}</p>
            </div>
            <div className="space-y-1 rounded border border-line bg-surface p-panel">
              <p className="font-mono text-sm text-accent">SYNA · SYNB · SYNC</p>
              <p className="font-mono text-xs text-muted">roic = nopat_ttm / avg(invested_capital)</p>
              <p className="font-mono text-xs text-muted">inputs: OperatingIncomeLoss, IncomeTaxExpenseBenefit, …</p>
            </div>
          </div>
        </Section>

        <Section title="Buttons and chips">
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary">Apply preset</Button>
            <Button>+ Add filter</Button>
            <Button variant="ghost">Reset</Button>
            <Button disabled>Disabled</Button>
            <IconButton label="Remove filter">✕</IconButton>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Chip>Technology</Chip>
            <Chip tone="accent">Ranked by ROIC {formatValue("frac", 0.5)} · FCF yield {formatValue("frac", 0.5)}</Chip>
            <Chip tone="warn">STALE</Chip>
            <Chip onRemove={() => {}} removeLabel="Remove sector Industrials">
              Industrials
            </Chip>
            <Badge title="2 flags">⚑ 2</Badge>
            <Badge tone="warn" title="Coverage: share of requested metrics present">{formatValue("frac", 0.64)}</Badge>
            <Tooltip tip="Tooltips open on hover and on keyboard focus.">
              <span className="text-sm text-accent-2 underline decoration-dotted underline-offset-2">Focus me</span>
            </Tooltip>
          </div>
        </Section>

        <Section title="Filters" note="Card, histogram with threshold marker, OR group, missing toggle.">
          <div className="grid gap-3 md:grid-cols-3">
            <div className="space-y-2 rounded border border-line bg-surface p-panel">
              <div className="flex items-center justify-between gap-2">
                <Tooltip tip="Return on invested capital · NOPAT / avg invested capital · TTM · frac">
                  <span className="text-sm font-medium">ROIC</span>
                </Tooltip>
                <IconButton label="Remove filter ROIC">✕</IconButton>
              </div>
              <div className="flex items-center gap-1.5">
                <select aria-label="Comparator" className="h-ctl rounded border border-line-strong bg-surface-2 px-1.5 text-sm">
                  <option>≥</option>
                  <option>≤</option>
                  <option>between</option>
                  <option>top % in sector</option>
                </select>
                <label className="flex h-ctl items-center rounded border border-line-strong bg-bg px-2 focus-within:border-accent">
                  <input aria-label="Threshold" defaultValue="15" inputMode="decimal" className="num w-14 bg-transparent text-right text-sm outline-none" />
                  <span className="ml-1 text-sm text-muted">%</span>
                </label>
              </div>
              <Histogram bins={BINS} threshold={0.15} passSide="above" passCount={1104} label={`ROIC distribution with threshold at ${formatValue("frac", 0.15)}`} />
              <label className="flex items-center gap-2 text-xs text-muted">
                <input type="checkbox" className="accent-accent" /> Missing values pass
              </label>
            </div>
            <div className="space-y-2 rounded border border-line bg-surface p-panel">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium">FCF yield</span>
                <IconButton label="Remove filter FCF yield">✕</IconButton>
              </div>
              <p className="num text-sm">≥ {formatValue("frac", 0.05)}</p>
              <Histogram bins={BINS.slice(4)} threshold={0.05} passSide="above" passCount={287} label="FCF yield distribution" />
            </div>
            <div className="space-y-2 rounded border border-dashed border-accent-2/70 bg-surface p-panel">
              <span className="rounded-sm bg-accent-2/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-widest text-accent-2 uppercase">
                Any of (OR)
              </span>
              <div className="rounded border border-line bg-surface-2 px-2 py-1.5 text-sm">Revenue growth ≥ {formatValue("frac", 0.05)}</div>
              <div className="rounded border border-line bg-surface-2 px-2 py-1.5 text-sm">Op margin Δ ≥ {formatValue("pp", 0.02)}</div>
              <Button variant="ghost" className="w-full justify-center">
                + Add to group
              </Button>
            </div>
          </div>
        </Section>

        <Section title="Sieve" note="Trays narrow per step; binding step in gold with a label; −k missing in amber.">
          <SieveBar steps={STEPS} onSelect={(s) => setSelected(s.label)} />
          <p className="text-xs text-muted" aria-live="polite">
            {selected ? `Selected step: ${selected} (scrolls to its filter on the screener)` : "Click a step."}
          </p>
          <SieveBar steps={STEPS} dimmed />
          <p className="text-xs text-muted">Loading state: previous counts, dimmed.</p>
        </Section>

        <Section title="Results table" note="Pinned ticker, tabular nums, — vs n/m with reasons, ⓘ info notes. Click a row.">
          <div className="overflow-x-auto rounded border border-line">
            <table className="w-full min-w-[760px] border-collapse text-sm">
              <thead className="bg-surface-2 text-left text-xs text-muted">
                <tr className="h-row">
                  <th scope="col" className="w-10 px-cell text-right font-medium">#</th>
                  <th scope="col" className="sticky left-0 z-10 bg-surface-2 px-cell font-medium">Ticker</th>
                  <th scope="col" className="px-cell font-medium">Name</th>
                  <th scope="col" className="px-cell font-medium">Sector</th>
                  {COLUMNS.map((c) => (
                    <th
                      key={c.key}
                      scope="col"
                      aria-sort={c.key === "market_cap" ? "descending" : "none"}
                      className="px-cell text-right font-medium"
                    >
                      <Tooltip tip={c.def} side="bottom">
                        <span className={c.key === "market_cap" ? "text-text" : ""}>
                          {c.label}
                          {c.key === "market_cap" && <span aria-hidden> ↓</span>}
                        </span>
                      </Tooltip>
                    </th>
                  ))}
                  <th scope="col" className="px-cell text-right font-medium">
                    <span aria-label="Flags">⚑</span>
                  </th>
                  <th scope="col" className="px-cell text-right font-medium">Cov.</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r, i) => (
                  <tr
                    key={r.ticker}
                    tabIndex={0}
                    onClick={() => setDrawerRow(r)}
                    onKeyDown={(e) => e.key === "Enter" && setDrawerRow(r)}
                    className={`group h-row cursor-pointer border-t border-line hover:bg-surface-2 focus-visible:bg-surface-2 ${r.fresh ? "glint-new" : ""}`}
                  >
                    <td className="num px-cell text-right text-muted">{i + 1}</td>
                    <td className="sticky left-0 bg-bg px-cell font-mono font-medium text-accent group-hover:bg-surface-2">{r.ticker}</td>
                    <td className="max-w-56 truncate px-cell">{r.name}</td>
                    <td className="px-cell text-muted">{r.sector}</td>
                    {COLUMNS.map((c) => (
                      <td key={c.key} className="num px-cell text-right">
                        <CellView col={c} cell={r.cells[c.key]} />
                      </td>
                    ))}
                    <td className="px-cell text-right">
                      <Badge tone={r.flags > 0 ? "warn" : "neutral"} title={`${r.flags} flags`}>
                        {r.flags}
                      </Badge>
                    </td>
                    <td className="num px-cell text-right text-muted">{formatValue("frac", r.coverage)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted">SYNB has the one-time “new entrant” glint (off with reduced motion).</p>
        </Section>

        <Section title="Near misses" note="Failed exactly one filter.">
          <ul className="divide-y divide-line rounded border border-line bg-surface text-sm">
            {NEAR_MISSES.map((m) => (
              <li key={m.ticker} className="flex h-row items-center gap-3 px-cell">
                <span className="w-14 font-mono text-accent">{m.ticker}</span>
                <span className="text-muted">failed {m.filter}:</span>
                <span className="num">{formatValue(m.unit, m.value)}</span>
                <span className="text-muted">
                  vs {m.cmp} {formatValue(m.unit, m.threshold)}
                </span>
              </li>
            ))}
          </ul>
        </Section>

        <Section title="States">
          <div className="grid gap-3 md:grid-cols-3">
            <div className="space-y-2 rounded border border-line bg-surface p-panel" aria-busy="true">
              <p className="text-xs text-muted">Loading</p>
              {[0, 1, 2].map((k) => (
                <div key={k} className="h-row animate-pulse rounded bg-surface-2" />
              ))}
            </div>
            <div className="space-y-1 rounded border border-line bg-surface p-panel">
              <p className="text-sm font-medium">No companies pass</p>
              <p className="text-sm text-muted">
                Loosen the binding filter: <span className="text-accent">ROIC ≥ {formatValue("frac", 0.15)}</span>
              </p>
            </div>
            <div role="alert" className="space-y-1 rounded border border-neg/60 bg-neg/10 p-panel">
              <p className="text-sm font-medium text-neg">API unreachable</p>
              <p className="text-sm text-muted">Showing the last results, greyed out.</p>
            </div>
          </div>
          <div className="rounded border border-line bg-surface p-panel text-sm">
            No build yet. Run <code className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-accent">glint refresh</code> first.
          </div>
        </Section>

        <footer className="border-t border-line pt-4 text-center text-xs text-muted">
          Educational tool. Not investment advice.
        </footer>
      </main>

      <Drawer
        open={drawerRow !== null}
        onClose={() => setDrawerRow(null)}
        title={
          drawerRow && (
            <>
              <span className="font-mono text-accent">{drawerRow.ticker}</span> {drawerRow.name}
            </>
          )
        }
        subtitle={drawerRow && `${drawerRow.sector} · NYSE · FY ends Dec · Latest filing 2025-11-04 (10-Q)`}
      >
        {drawerRow && (
          <div className="space-y-6">
            <section className="space-y-2">
              <h3 className="text-xs font-semibold tracking-widest text-muted uppercase">Profitability</h3>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                {COLUMNS.map((c) => (
                  <div key={c.key} className="flex items-center justify-between rounded bg-surface-2 px-cell py-1.5">
                    <dt className="text-muted">{c.label}</dt>
                    <dd className="num">
                      <CellView col={c} cell={drawerRow.cells[c.key]} />
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
            <section className="space-y-2">
              <h3 className="text-xs font-semibold tracking-widest text-muted uppercase">Flags</h3>
              <div className="rounded border border-warn/50 bg-warn/10 p-panel text-sm">
                <p className="font-medium">Share count is up {formatValue("frac", 0.072)} in a year. What&apos;s driving the dilution?</p>
                <p className="mt-1 text-xs text-muted">Evidence: dei:EntityCommonStockSharesOutstanding {formatCount(41.2e6)} → {formatCount(44.2e6)}</p>
              </div>
            </section>
            <section className="space-y-2">
              <h3 className="text-xs font-semibold tracking-widest text-muted uppercase">Sources</h3>
              <p className="font-mono text-xs text-accent-2">0000000000-25-000001 · 10-Q</p>
              <p className="text-xs text-muted">Sparklines (Recharts) live here in the real drawer, not in table rows.</p>
            </section>
          </div>
        )}
      </Drawer>
    </div>
  );
}
