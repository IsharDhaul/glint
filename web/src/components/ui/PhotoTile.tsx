import type { ReactNode } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import type { ForestPhoto } from "@/lib/forest";

/** A product panel floating on its page's part of the forest (HANDOFF.md §4): radius 18. */
export function PhotoTile({ photo, sizes, className = "", children }: { photo: ForestPhoto; sizes?: string; className?: string; children: ReactNode }) {
  return (
    <Backdrop photo={photo} shade="tile" sizes={sizes} className={`rounded-tile px-8 py-11 ring-1 ring-line ${className}`}>
      {children}
    </Backdrop>
  );
}
