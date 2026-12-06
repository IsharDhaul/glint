"use client";

import * as RadixScrollArea from "@radix-ui/react-scroll-area";
import type { ReactNode } from "react";

/**
 * A scrolling region with a quiet, themed scrollbar (a transcript, a slide strip, a long list in
 * a panel). The region is focusable and named, so it can be scrolled from the keyboard.
 */
export function ScrollArea({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <RadixScrollArea.Root className={`overflow-hidden ${className}`}>
      <RadixScrollArea.Viewport tabIndex={0} role="region" aria-label={label} className="size-full rounded-[inherit]">
        {children}
      </RadixScrollArea.Viewport>
      <RadixScrollArea.Scrollbar orientation="vertical" className="flex w-2 touch-none p-0.5 select-none">
        <RadixScrollArea.Thumb className="flex-1 rounded-full bg-line-strong" />
      </RadixScrollArea.Scrollbar>
    </RadixScrollArea.Root>
  );
}
