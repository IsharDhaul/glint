"use client";

import { buttonClass } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { openPalette } from "@/components/layout/CommandPalette";

/** Research has no index page: a company page opens from search, so this opens the palette.
 * `look="link"` sets it like the other entries' text links (it is still a button: it opens a
 * dialog, it doesn't navigate). */
export function FindCompany({ look = "button", className = "" }: { look?: "button" | "link"; className?: string }) {
  return (
    <button type="button" onClick={openPalette} aria-keyshortcuts="Meta+K Control+K /" className={look === "button" ? buttonClass("secondary") : `inline-flex min-h-8 items-center ${className}`}>
      {look === "button" && <Icon name="search" />}
      Find a company
    </button>
  );
}
