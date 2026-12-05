"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Menu } from "@/components/ui/Menu";
import { SettingsMenu, ThemeToggle } from "@/components/PrefsToggles";
import { CommandPalette, openPalette } from "./CommandPalette";
import { AsOfLine } from "./AsOfLine";
import { NAV_ALL } from "./nav";
import { ShortcutsHelp } from "./ShortcutsHelp";

/** The wordmark's glyph: a tray with its kept share filled (the sieve, PLAN.md explore/). */
function Glyph() {
  return (
    <span aria-hidden className="relative inline-block size-3.5 rounded-control border-2 border-band-ink">
      <span className="absolute inset-x-0.5 bottom-0.5 h-1 bg-band-ink" />
    </span>
  );
}

/** The top band: wordmark, the paper-only tag, ⌘K search, theme, settings and the shortcut sheet.
 * Below xl the rail folds into the Menu here, so the band is one row at every width. */
export function AppHeader() {
  const path = usePathname();
  const router = useRouter();
  const items = NAV_ALL.flatMap((n) => {
    if (n.kind === "pending") return [];
    const current = n.match(path);
    return {
      id: n.label,
      label: current ? (
        <span className="font-semibold">
          {n.label}
          <span className="sr-only">, current page</span>
        </span>
      ) : (
        n.label
      ),
      onSelect: () => (n.kind === "link" ? router.push(n.href) : openPalette()),
    };
  });
  return (
    <header className="sticky top-banner z-20">
      <div className="flex h-12 items-center gap-x-4 bg-band px-4">
        <Link href="/" className="inline-flex items-center gap-2 text-section font-semibold text-band-ink">
          <Glyph />
          Glint
        </Link>
        <span className="hidden border-l border-band-soft/40 pl-4 text-meta text-band-soft lg:inline">Paper only · no real money</span>
        <div className="ml-auto flex items-center gap-2">
          <CommandPalette />
          <div className="hidden md:block">
            <ThemeToggle />
          </div>
          <SettingsMenu />
          {/* Below xl the rail is hidden, so the Menu is the page's navigation landmark. */}
          <nav aria-label="Site menu" className="xl:hidden">
            <Menu label="Menu" variant="band" items={items} />
          </nav>
          <ShortcutsHelp />
        </div>
      </div>
      <div className="border-b border-line bg-ground px-4 py-1">
        <AsOfLine />
      </div>
    </header>
  );
}

export function AppFooter() {
  return (
    <footer className="border-t border-line px-4 py-4 text-meta text-muted">
      Educational tool. Not investment advice. Fundamentals come from SEC XBRL filings; prices are a labelled second tier.{" "}
      <Link href="/about" className="whitespace-nowrap text-ink-soft underline decoration-line-strong underline-offset-4 hover:decoration-ink">
        How Glint works
      </Link>
    </footer>
  );
}
