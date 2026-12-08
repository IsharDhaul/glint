import type { ReactNode } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import type { Place } from "@/lib/sky";

/**
 * A module page opens under the sky (docs/design/DUNE.md): the Cliffs faint behind the title,
 * fading into the ground. The title is display type sized against the page shell (DUNE.md §4).
 * `crumb` is the trail and any provenance label; `actions` sit beside or under the title.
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
  /** The band's name (see lib/sky.ts); it no longer picks a photo. */
  photo?: Place;
  crumb?: ReactNode;
  title: ReactNode;
  lead?: ReactNode;
  actions?: ReactNode;
  /** A shorter band, for pages whose content should start high (a company's detail). */
  compact?: boolean;
  /** Above the title block, inside the band (the shell's top bar on header pages). */
  children?: ReactNode;
}) {
  return (
    // The band starts under the see-through top bar and the as-of line (tokens.css --shell-h).
    <Backdrop photo={photo} shade="header" priority shared className="-mt-shell">
      <div aria-hidden className="h-shell" />
      {children}
      <header className={`mx-auto w-full max-w-290 px-4 sm:px-10 ${compact ? "pt-8 pb-8 sm:pt-10 sm:pb-9" : "pt-10 pb-10 sm:pt-16 sm:pb-14"}`}>
        {/* Small text over the sky gets its own shade, as the as-of line does. */}
        {crumb && <div className="flex w-fit flex-wrap items-center gap-2.5 rounded-control bg-ground/80 px-2 py-0.5 text-meta text-ink-soft backdrop-blur-sm">{crumb}</div>}
        <div className="mt-3.5 flex flex-wrap items-end gap-6">
          <div className="min-w-0 flex-1 basis-96">
            <h1 className="sky-text max-w-215 font-display text-display font-semibold text-ink">{title}</h1>
            {lead && <p className="sky-text mt-3 max-w-160 text-lead text-ink">{lead}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2.5">{actions}</div>}
        </div>
      </header>
    </Backdrop>
  );
}
