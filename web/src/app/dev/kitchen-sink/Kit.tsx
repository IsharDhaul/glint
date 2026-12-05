"use client";

import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { CountTick } from "@/components/ui/CountTick";
import { KpiStrip, Panel } from "@/components/ui/Panel";
import { Popover } from "@/components/ui/Popover";
import { Provenance } from "@/components/ui/Provenance";
import { Skeleton, TableSkeleton } from "@/components/ui/Skeleton";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { Table, Td, Th, Tr } from "@/components/ui/Table";
import { Tabs } from "@/components/ui/Tabs";
import { TickerPreview } from "@/components/ui/TickerPreview";
import { DateText, Id, Num } from "@/components/ui/Type";
import { useReducedMotion } from "@/components/ui/motion";
import { formatCount, formatValue } from "@/lib/format";
import { THEME_LABEL, THEMES, type Theme } from "@/lib/tokens";

// WT-23's kit, drawn once per theme side by side: each column sets data-theme, which re-themes
// everything inside it. Every value is a hand-written sample in storage units (SYN tickers),
// labelled Illustrative where a panel would otherwise read as data.

const ROWS = [
  { ticker: "SYN0001", name: "Synthetic Co 0001", weight: 0.084, ret: 0.126 },
  { ticker: "SYN0002", name: "Synthetic Co 0002", weight: 0.061, ret: -0.042 },
  { ticker: "SYN0003", name: "Synthetic Co 0003", weight: 0.032, ret: 0.018 },
];

function Signed({ v }: { v: number }) {
  return (
    <span className={v >= 0 ? "text-pos" : "text-neg"}>
      <Icon name={v >= 0 ? "caret-up" : "caret-down"} className="mr-0.5" />
      {v >= 0 ? "+" : ""}
      {formatValue("frac", v)}
    </span>
  );
}

function KitColumn({ theme }: { theme: Theme }) {
  const [tab, setTab] = useState("overview");
  const [count, setCount] = useState(164);
  const reduced = useReducedMotion();
  return (
    <div data-theme={theme} data-kit-column={theme} className="min-w-0 space-y-4 rounded-sheet border border-line p-4">
      <p className="text-section font-semibold text-ink">{THEME_LABEL[theme]}</p>

      <Panel title="Panel" meta={<Provenance kind="real" detail="Build data" />} actions={<Button variant="ghost">Action</Button>}>
        <p className="text-label">The printed sheet: paper on the ground under a firm rule, no box. The header holds a title, a provenance label and actions.</p>
      </Panel>

      <Panel title="Provenance labels">
        <div className="flex flex-wrap gap-3">
          <Provenance kind="real" detail="Real closes" />
          <Provenance kind="illustrative" detail="Agent draft, grounded" />
          <Provenance kind="fictional" detail="Fictional sample call" />
        </div>
      </Panel>

      <Provenance kind="illustrative" detail="Sample figures for the KPI strip" />
      <KpiStrip
        items={[
          { label: "Sample value", value: formatValue("usd", 1_012_430) },
          { label: "Sample return", value: <Signed v={0.0124} /> },
          { label: "Sample drawdown", value: <Signed v={-0.031} /> },
        ]}
      />

      <Panel title="Table" meta={<Provenance kind="illustrative" detail="Sample rows" />}>
        <Table caption="Sample positions">
          <thead>
            <tr>
              <Th>Ticker</Th>
              <Th>Name</Th>
              <Th num>Weight</Th>
              <Th num>Return</Th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((r) => (
              <Tr key={r.ticker}>
                <Td>
                  <TickerPreview ticker={r.ticker} />
                </Td>
                <Td>{r.name}</Td>
                <Td num crisp>
                  {formatValue("frac", r.weight)}
                </Td>
                <Td num>
                  <Signed v={r.ret} />
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
        <p className="mt-2 text-meta text-muted">Hover or focus a ticker for its preview (one popover at a time).</p>
      </Panel>

      <Panel title="Tabs">
        <Tabs
          label={`Sample tabs (${THEME_LABEL[theme]})`}
          selected={tab}
          onSelect={setTab}
          tabs={[
            { id: "overview", label: "Overview" },
            { id: "valuation", label: "Valuation" },
            { id: "sources", label: "Sources" },
            { id: "calls", label: "Calls", disabled: true },
          ]}
        >
          <p className="text-label">The {tab} tab. ←/→ move between tabs; the disabled one is skipped.</p>
        </Tabs>
      </Panel>

      <Panel title="Popover">
        <div className="flex flex-wrap gap-2">
          <Popover
            mode="click"
            label="Sample popover"
            trigger={(p) => (
              <button {...(p as object)} type="button" className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft">
                Click popover
              </button>
            )}
          >
            <p className="text-label text-ink">Opening another closes this one.</p>
            <a href="/metrics" className="mt-1 inline-block text-label text-brand underline underline-offset-2">
              A control inside: the metric dictionary
            </a>
          </Popover>
          <Popover
            trigger={(p) => (
              <span {...(p as object)} tabIndex={0} className="cursor-help rounded-control text-label text-ink-soft underline decoration-dotted underline-offset-2">
                Hover popover
              </span>
            )}
          >
            Illustrative source: <Id>0000000000-26-000001</Id>, filed <DateText iso="2026-01-02">2 Jan 2026</DateText> (a sample, not a real filing).
          </Popover>
        </div>
      </Panel>

      <Panel title="Count tick">
        <div className="flex items-center gap-3">
          <span className="text-figure font-semibold text-ink">
            <CountTick value={count} />
          </span>
          <Button onClick={() => setCount((c) => (c === 164 ? 1104 : 164))}>Change the count</Button>
        </div>
        <p className="mt-2 text-meta text-muted">
          {reduced ? "Reduced motion is on: the value changes at once." : "Ticks over 200 ms with a short magenta underline."} Now {formatCount(count)}.
        </p>
      </Panel>

      <Panel title="Skeletons">
        <div role="status" className="space-y-2" aria-busy="true" aria-label="Loading sample">
          <Skeleton shape="figure" width="30%" />
          <Skeleton shape="line" width="80%" />
          <Skeleton shape="line" width="55%" />
        </div>
        <div className="mt-3">
          <TableSkeleton label="Loading sample table" rows={3} cols={4} />
        </div>
      </Panel>

      <EmptyState title="No positions yet" figure="vault" on="ground" action={<Button variant="primary">Start the paper fund</Button>}>
        An empty state says what isn&apos;t here and offers the next action.
      </EmptyState>

      <ErrorState source="Prices" detail="The rest of the page still works; only this panel waits." onRetry={() => {}} />

      <p className="text-meta text-muted">
        Type: words in Plex Sans; <Num>1,104</Num>, <DateText iso="2026-12-04">4 Dec 2026</DateText> and <Id>us-gaap:Revenues</Id> in Plex Mono.
      </p>
    </div>
  );
}

export function KitBothThemes({ extra }: { extra?: (theme: Theme) => ReactNode }) {
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {THEMES.map((t) => (
        <div key={t} className="min-w-0 space-y-4">
          <KitColumn theme={t} />
          {extra?.(t)}
        </div>
      ))}
    </div>
  );
}
