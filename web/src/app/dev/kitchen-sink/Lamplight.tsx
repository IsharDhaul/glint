"use client";

import { useState } from "react";
import Image from "next/image";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Figure } from "@/components/ui/Figure";
import { PageHeader } from "@/components/ui/PageHeader";
import { PhotoTile } from "@/components/ui/PhotoTile";
import { PreviewFrame } from "@/components/ui/PreviewFrame";
import { Provenance } from "@/components/ui/Provenance";
import { ScrollArea } from "@/components/ui/ScrollArea";
import { Select } from "@/components/ui/Select";
import { Slider } from "@/components/ui/Slider";
import { SplitView } from "@/components/ui/SplitView";
import { Surface } from "@/components/ui/Surface";
import { notify } from "@/components/ui/Toast";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { Wordmark } from "@/components/ui/Wordmark";
import { SKY, skySrc, type SkyImage } from "@/lib/sky";
import { formatFrac, formatUsd } from "@/lib/format";

// The design system's shared parts (Dune, docs/design/DUNE.md; Lamplight's layouts): the
// wordmark, depth, type, the sky and the components pages are built from. Every value is a
// hand-written sample.

const RANGES = [
  { value: "1y", label: "1Y" },
  { value: "3y", label: "3Y" },
  { value: "5y", label: "5Y" },
  { value: "max", label: "Max" },
] as const;
const COMPARE = [
  { value: "spy", label: "Against SPY" },
  { value: "peer", label: "Against a peer" },
  { value: "none", label: "No comparison" },
] as const;
const DEBATE = ["Analyst proposes 4.0% of the fund.", "Mandate check: 2.5% is the most that passes.", "Risk manager accepts 2.5%.", "Portfolio manager approves 2.5%."];
const AGENTS = [
  { name: "Analyst", cls: "bg-agent-analyst" },
  { name: "Risk manager", cls: "bg-agent-risk" },
  { name: "Portfolio manager", cls: "bg-agent-pm" },
];
const SKIES = Object.keys(SKY) as SkyImage[];

export function Lamplight() {
  const [nav, setNav] = useState(1_042_310);
  const [growth, setGrowth] = useState(0.09);
  const [range, setRange] = useState<(typeof RANGES)[number]["value"]>("5y");
  const [compare, setCompare] = useState<(typeof COMPARE)[number]["value"]>("spy");
  const [open, setOpen] = useState(false);

  return (
    <div className="space-y-8" data-testid="lamplight">
      <div className="flex flex-wrap items-end gap-x-10 gap-y-4">
        <Wordmark size="display" />
        <Wordmark />
        <Wordmark size="footer" />
        <p className="max-w-prose text-prose">The brand is the word, in Cormorant Garamond Bold. There is no logo mark. The agent is Nebula, Glint&apos;s only product name; a model is shown by Anthropic&apos;s own name (Haiku 5.5, Sonnet 5.5, Opus 5.5), and effort by Anthropic&apos;s levels (DUNE.md D11).</p>
      </div>

      <div className="grid gap-4 md:grid-cols-4">
        <Surface kind="well" className="p-4">
          <div className="text-label text-ink">Well</div>
          <p className="text-meta text-muted">Chart beds, the deck canvas, transcripts.</p>
        </Surface>
        <div className="p-4">
          <div className="text-label text-ink">Ground</div>
          <p className="text-meta text-muted">The page itself.</p>
        </div>
        <Surface kind="card" className="p-4">
          <div className="text-label text-ink">Card</div>
          <p className="text-meta text-muted">Paper, a hairline and a top highlight.</p>
        </Surface>
        <Surface kind="lift" className="p-4">
          <div className="text-label text-ink">Lift</div>
          <p className="text-meta text-muted">Product panels over the sky, overlays.</p>
        </Surface>
      </div>

      <div className="space-y-2">
        <p className="font-display text-headline font-medium text-ink">Sift 3,921 companies down to the few worth your time</p>
        <p className="max-w-170 font-display text-report text-ink-soft">Titles are set in Schibsted Grotesk. Interface text stays in Atkinson, figures in Plex Sans, and ids in Plex Mono.</p>
      </div>

      <div className="overflow-hidden rounded-tile ring-1 ring-line">
        <PageHeader
          photo="research-rings"
          crumb={
            <>
              <span>Research</span>
              <Provenance kind="illustrative" detail="sample" />
            </>
          }
          title="A page header under the sky"
          lead="The Cliffs sit faint behind the title, fading in from the top and out into the ground."
          actions={<Button variant="primary">Primary action</Button>}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <PhotoTile photo="room-mushrooms">
          <Surface kind="lift" className="space-y-4 p-6">
            <div className="flex flex-wrap items-end gap-8">
              <Figure value={nav} format={formatUsd} label="Fund value" note="Moves only when a close lands" />
              <Figure value={growth} format={formatFrac} label="Growth assumed" size="md" tone="brand" />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setNav((v) => v + 4210)}>A new close lands</Button>
              <Button onClick={() => notify("Added to fund watchlist", { description: "The agents draw proposals from this list." })}>Show a toast</Button>
              <Button onClick={() => setOpen(true)}>Open a dialog</Button>
            </div>
          </Surface>
        </PhotoTile>

        <Surface kind="card" className="space-y-5 p-6">
          <div>
            <div className="flex justify-between text-label">
              <span>Growth, next 10 years</span>
              <span className="num text-ink">{formatFrac(growth)}</span>
            </div>
            <Slider label="Growth, next 10 years" value={growth} min={0} max={0.2} step={0.005} onChange={setGrowth} valueText={formatFrac(growth)} />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <ToggleGroup label="Chart range" value={range} onChange={setRange} options={RANGES} />
            <Select label="Comparison" value={compare} onChange={setCompare} options={COMPARE} />
          </div>
          <div className="flex flex-wrap gap-4">
            {AGENTS.map((a) => (
              <span key={a.name} className="inline-flex items-center gap-2 text-label">
                <span aria-hidden className={`size-2.5 rounded-full ${a.cls}`} />
                {a.name}
              </span>
            ))}
          </div>
        </Surface>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Surface kind="card" className="p-6">
          <PreviewFrame kind="illustrative" detail="a recorded debate" steps={DEBATE.length}>
            {(step) => (
              <ol className="space-y-2">
                {DEBATE.map((line, i) => (
                  <li key={line} className={`rounded-control border-l-2 bg-well px-3 py-2 text-label transition-colors duration-200 ${i <= step ? "border-brand text-ink" : "border-transparent text-muted"}`}>
                    {line}
                  </li>
                ))}
              </ol>
            )}
          </PreviewFrame>
        </Surface>

        <Surface kind="card" className="p-3">
          <SplitView
            className="h-52"
            panes={[
              {
                id: "strip",
                label: "Slides",
                defaultSize: 28,
                content: (
                  <ScrollArea label="Slides" className="h-52">
                    <ul className="space-y-2 p-2">
                      {["Long thesis", "Variant view", "Valuation", "Catalysts", "Risks", "What would change our mind", "Sizing"].map((s) => (
                        <li key={s} className="rounded-control bg-well px-2.5 py-2 text-meta">
                          {s}
                        </li>
                      ))}
                    </ul>
                  </ScrollArea>
                ),
              },
              { id: "stage", label: "Canvas", defaultSize: 72, content: <div className="dotted-canvas flex h-52 items-center justify-center rounded-control text-meta text-muted">The deck canvas: drag the divider</div> },
            ]}
          />
        </Surface>
      </div>

      <div>
        <p className="mb-3 max-w-prose text-prose">
          The sky: four telescope photographs graded to the palette (web/scripts/grade-sky.py). Page headers show the Cliffs at 14%; the others wait for the moving sky (WT-58).
        </p>
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {SKIES.map((name) => (
            <li key={name} className="space-y-1.5">
              <div className="relative h-36 overflow-hidden rounded-panel bg-ground ring-1 ring-line">
                <Image src={skySrc(name)} alt={SKY[name]} fill sizes="(min-width: 64rem) 25vw, 50vw" className="object-cover" />
              </div>
              <p className="text-meta text-muted">{SKY[name]}</p>
            </li>
          ))}
        </ul>
      </div>

      <Dialog open={open} onOpenChange={setOpen} title="Change the mandate?" description="A change makes a new version. Earlier decisions keep the version they were made under.">
        <div className="flex justify-end gap-2">
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => setOpen(false)}>
            Save as version 4
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
