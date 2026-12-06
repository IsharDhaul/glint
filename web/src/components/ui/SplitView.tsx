"use client";

import type { ReactNode } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";

/**
 * Resizable regions side by side (HANDOFF.md §6): comparing companies, the deck canvas with
 * its slide strip and source panel, the fund view. Each pane has a default share and a floor;
 * the separators are keyboard-operable (arrow keys) and show the hand on focus and drag.
 */
export function SplitView({ panes, className = "" }: { panes: { id: string; label: string; defaultSize: number; minSize?: number; content: ReactNode }[]; className?: string }) {
  return (
    <Group orientation="horizontal" className={className}>
      {panes.map((p, i) => (
        <SplitPane key={p.id} pane={p} last={i === panes.length - 1} />
      ))}
    </Group>
  );
}

function SplitPane({ pane, last }: { pane: { id: string; label: string; defaultSize: number; minSize?: number; content: ReactNode }; last: boolean }) {
  return (
    <>
      <Panel id={pane.id} defaultSize={`${pane.defaultSize}%`} minSize={`${pane.minSize ?? 15}%`} aria-label={pane.label} className="min-w-0">
        {pane.content}
      </Panel>
      {!last && <Separator className="mx-1.5 w-1 shrink-0 rounded-full bg-line transition-colors duration-150 hover:bg-line-strong focus-visible:bg-hand data-[separator=active]:bg-hand" />}
    </>
  );
}
