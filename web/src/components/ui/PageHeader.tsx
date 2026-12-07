import type { ReactNode } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import type { ForestPhoto } from "@/lib/forest";

/**
 * A module page opens with its part of the forest (HANDOFF.md §3): a photo band with the title
 * in Fraunces, fading into the ground. `crumb` is the trail and any provenance label; `actions`
 * sit beside or under the title.
 */
export function PageHeader({
  photo,
  crumb,
  title,
  lead,
  actions,
  compact = false,
  children,
}: {
  photo: ForestPhoto;
  crumb?: ReactNode;
  title: ReactNode;
  lead?: ReactNode;
  actions?: ReactNode;
  /** A shorter band, for pages whose content should start high (a company's detail). */
  compact?: boolean;
  /** Above the title block, inside the photo (the shell's top bar on photo pages). */
  children?: ReactNode;
}) {
  return (
    // The photo starts under the see-through top bar and the as-of line (tokens.css --shell-h).
    <Backdrop photo={photo} shade="header" priority shared className="-mt-shell">
      <div aria-hidden className="h-shell bg-linear-to-b/oklab from-ground/80 to-transparent" />
      {children}
      <header className={`mx-auto w-full max-w-290 px-4 sm:px-10 ${compact ? "pt-8 pb-8 sm:pt-10 sm:pb-9" : "pt-10 pb-10 sm:pt-18 sm:pb-14"}`}>
        {/* Small text on the photo gets its own shade, as the as-of line does (HANDOFF §4). */}
        {crumb && <div className="flex w-fit flex-wrap items-center gap-2.5 rounded-control bg-ground/80 px-2 py-0.5 text-meta text-ink-soft backdrop-blur-sm">{crumb}</div>}
        <div className="mt-3.5 flex flex-wrap items-end gap-6">
          <div className="min-w-0 flex-1 basis-96">
            <h1 className="max-w-215 font-display text-headline font-medium text-ink sm:text-display">{title}</h1>
            {lead && <p className="mt-2.5 max-w-160 text-prose text-ink">{lead}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2.5">{actions}</div>}
        </div>
      </header>
    </Backdrop>
  );
}
