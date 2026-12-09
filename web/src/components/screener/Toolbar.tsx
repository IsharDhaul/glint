"use client";

import { IconSwap } from "@/components/ui/IconSwap";
import { useId, useState, memo } from "react";
import { Backdrop } from "@/components/ui/Backdrop";
import { Button } from "@/components/ui/Button";
import { Menu } from "@/components/ui/Menu";
import type { components } from "@/lib/api/types";
import { UniverseControl } from "./UniverseControl";
import type { Screen } from "@/lib/screen/types";

type Universe = components["schemas"]["Universe"];
type PresetSummary = components["schemas"]["PresetSummary"];

export const Toolbar = memo(function Toolbar({
  name,
  universe,
  onUniverse,
  presets,
  onPreset,
  buildCount,
  excluded,
  removedBy = null,
  onExport,
  onShare,
  onSave,
  compact = false,
  universeOpen = false,
  onUniverseOpen = () => {},
}: {
  name: string;
  universe: Screen["universe"];
  onUniverse: (patch: Partial<Universe>) => void;
  presets: PresetSummary[];
  onPreset: (id: string) => void;
  buildCount: number | null;
  /** Companies outside the universe: the funnel's universe step `removed`. */
  excluded: number | null;
  /** The universe step's `removed_by`: `excluded` by the first rule each company fails. */
  removedBy?: Record<string, number> | null;
  onExport: () => Promise<string | void>;
  onShare: () => Promise<void>;
  /** Open the save dialog: the screen is kept and runs again on every new build. */
  onSave: () => void;
  /** Phones: CSV and Share move into a menu. */
  compact?: boolean;
  /** The universe panel, controlled so the sieve's universe tray can open it. */
  universeOpen?: boolean;
  onUniverseOpen?: (open: boolean) => void;
}) {
  const titleId = useId();
  const [busy, setBusy] = useState<"export" | "share" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [done, setDone] = useState<"export" | "share" | null>(null);

  const run = async (kind: "export" | "share", fn: () => Promise<string | void>, done: string) => {
    setBusy(kind);
    try {
      const said = await fn();
      setNotice(typeof said === "string" ? said : done);
      setDone(kind);
      setTimeout(() => setDone((d) => (d === kind ? null : d)), 1500);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : kind === "share" ? "Couldn't copy the link. Copy it from the address bar." : "Couldn't download the CSV. Try again.");
    } finally {
      setBusy(null);
      setTimeout(() => setNotice(null), 2500);
    }
  };

  return (
    // A region named by the screen, so the title and universe sit in a landmark (main starts below).
    // The screener's band (lib/sky.ts): the photo is its own clipped
    // layer, so the Presets and Universe panels can open over the page below.
    <section aria-labelledby={titleId} className="relative isolate z-10 -mt-shell flex flex-wrap items-end gap-x-3 gap-y-2 px-4 pt-6 pb-4 sm:px-10 sm:pt-10 sm:pb-5">
      <div aria-hidden className="-mx-4 h-shell basis-full bg-linear-to-b/oklab from-ground/80 to-transparent sm:-mx-10" />
      <Backdrop photo="screener-floor" shade="header" priority shared className="absolute! inset-0 -z-10" />
      <h1
        id={titleId}
        className={`mr-1 truncate font-display text-title font-medium text-ink sm:text-headline ${compact ? "min-w-0 basis-full" : "max-w-[60%]"}`}
        title={name}
      >
        {name}
      </h1>
      {/* Phones: the title and actions share the first row, the universe takes the second. */}
      <div className={compact ? "order-last basis-full" : "flex items-center gap-2 pb-1.5"}>
        <UniverseControl
          universe={universe}
          onUniverse={onUniverse}
          excluded={excluded}
          removedBy={removedBy}
          buildCount={buildCount}
          open={universeOpen}
          onOpenChange={onUniverseOpen}
        />
      </div>
      <div className="ml-auto flex items-center gap-1 sm:pb-1.5">
        <span aria-live="polite" className="mr-1 text-meta text-muted">
          {notice}
        </span>
        <Menu
          label="Presets"
          items={presets.map((p) => ({ id: p.id, label: p.name, hint: p.summary, onSelect: () => onPreset(p.id) }))}
        />
        {compact ? (
          <Menu
            label="More"
            items={[
              { id: "save", label: "Save screen", onSelect: onSave },
              { id: "share", label: "Copy share link", onSelect: () => void run("share", onShare, "Link copied.") },
              { id: "export", label: "Download CSV", onSelect: () => void run("export", onExport, "CSV downloaded.") },
            ]}
          />
        ) : (
          <>
            <Button onClick={onSave} aria-label="Save this screen">
              Save
            </Button>
            <Button onClick={() => run("export", onExport, "CSV downloaded.")} disabled={busy !== null} aria-label="Export CSV">
              <IconSwap name={done === "export" ? "check" : "download"} names={["download", "check"]} /> CSV
            </Button>
            <Button onClick={() => run("share", onShare, "Link copied.")} disabled={busy !== null} aria-label="Copy share link">
              <IconSwap name={done === "share" ? "check" : "link"} names={["link", "check"]} /> Share
            </Button>
          </>
        )}
      </div>
    </section>
  );
});
