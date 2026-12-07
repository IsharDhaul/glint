"use client";

import * as RadixDialog from "@radix-ui/react-dialog";
import { type ReactNode, useRef } from "react";
import { Icon } from "@/components/ui/Icon";

/**
 * A modal dialog on a lifted surface. Radix behaviour: focus is trapped and returned, Esc and
 * the scrim close it, and the title names it for screen readers. Use it for a decision that
 * needs the user's full attention (confirm a delete, change the mandate); a side panel that
 * keeps the page in view is the Drawer.
 *
 * The dialog is opened by state, not by a Radix trigger, so Radix has no trigger to give focus
 * back to. The element that had focus when it opened is remembered and gets focus back on close.
 */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  const opener = useRef<HTMLElement | null>(null);
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-scrim" />
        <RadixDialog.Content
          onOpenAutoFocus={() => {
            opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          }}
          onCloseAutoFocus={(e) => {
            if (opener.current?.isConnected) {
              e.preventDefault();
              opener.current.focus();
            }
          }}
          className="fixed top-1/2 left-1/2 z-50 max-h-[85dvh] w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-sheet bg-raised p-6 shadow-lift">
          <div className="flex items-start gap-4">
            <div className="min-w-0 flex-1">
              <RadixDialog.Title className="font-display text-title font-medium text-ink">{title}</RadixDialog.Title>
              {description && <RadixDialog.Description className="mt-1 text-label text-ink-soft">{description}</RadixDialog.Description>}
            </div>
            <RadixDialog.Close aria-label="Close" className="inline-flex size-ctl items-center justify-center rounded-control text-muted hover:bg-dune hover:text-ink-soft">
              <Icon name="close" />
            </RadixDialog.Close>
          </div>
          <div className="mt-4">{children}</div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
