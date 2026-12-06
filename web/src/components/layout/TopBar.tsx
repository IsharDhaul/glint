"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Menu } from "@/components/ui/Menu";
import { Wordmark } from "@/components/ui/Wordmark";
import { SettingsMenu } from "@/components/PrefsToggles";
import { FOREST_CREDITS } from "@/lib/forest";
import { CommandPalette, openPalette } from "./CommandPalette";
import { AsOfLine } from "./AsOfLine";
import { LIBRARY_DOORS, NAV_ALL, NAV_MAIN, type NavEntry } from "./nav";
import { ShortcutsHelp } from "./ShortcutsHelp";

const ITEM = "relative inline-flex h-14 items-center px-2.5 text-label transition-colors duration-150 ease-out";
// The current page: ink text and a short gold rule under it (brand stays a small mark).
const CURRENT = "font-semibold text-band-ink after:absolute after:inset-x-2.5 after:bottom-3 after:h-0.5 after:rounded-full after:bg-brand";
const REST = "text-band-soft hover:text-band-ink";

function Entry({ entry, path }: { entry: NavEntry; path: string }) {
  const current = entry.match(path);
  const cls = `${ITEM} ${current ? CURRENT : REST}`;
  if (entry.kind === "search")
    return (
      <button type="button" onClick={openPalette} aria-current={current ? "page" : undefined} aria-haspopup="dialog" className={cls}>
        {entry.label}
      </button>
    );
  return (
    <Link href={entry.href} aria-current={current ? "page" : undefined} className={cls}>
      {entry.label}
    </Link>
  );
}

/**
 * The top bar on every page (HANDOFF.md §3): the wordmark, the modules, ⌘K search, settings and
 * the way into the fund. There is no side rail. Below xl the modules fold into the Menu, so the
 * bar is one row at every width. The as-of line sits under it on every page (SPEC §2.11).
 */
export function TopBar() {
  const path = usePathname();
  const router = useRouter();
  const items = NAV_ALL.map((n) => {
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
      <div className="flex h-14 items-center gap-x-3 border-b border-line bg-band px-4 sm:gap-x-5 sm:px-6">
        <Link href="/" aria-label="Glint, home" className="inline-flex items-center pb-1">
          <Wordmark on="band" />
        </Link>
        <nav aria-label="Main" className="hidden xl:block">
          <ul className="flex items-center">
            {NAV_MAIN.map((e) => (
              <li key={e.label}>
                <Entry entry={e} path={path} />
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
          <CommandPalette />
          <SettingsMenu />
          {/* Below xl the modules are hidden, so the Menu is the page's navigation landmark. */}
          <nav aria-label="Site menu" className="xl:hidden">
            <Menu label="Menu" variant="band" align="end" items={items} />
          </nav>
          <ShortcutsHelp />
          <Link
            href="/fund"
            className="hidden h-8 items-center rounded-control bg-brand px-3 text-label font-medium text-on-brand transition-colors duration-150 ease-out hover:bg-brand/90 md:inline-flex"
          >
            Open your fund
          </Link>
        </div>
      </div>
      <div className="border-b border-line bg-ground px-4 py-1 sm:px-6">
        <AsOfLine />
      </div>
    </header>
  );
}

/** Wordmark left; the disclaimer, the reference pages and the photo credits right (HANDOFF.md §3). */
export function AppFooter() {
  return (
    <footer className="border-t border-line px-4 py-8 sm:px-6">
      <div className="mx-auto flex w-full max-w-290 flex-wrap items-start gap-x-12 gap-y-5">
        <Wordmark size="footer" />
        <div className="min-w-0 flex-1 basis-80 space-y-2 text-meta text-muted">
          <p className="text-ink-soft">Educational tool. Not investment advice. Paper money only.</p>
          <p>Fundamentals come from SEC XBRL filings; prices are a labelled second tier.</p>
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {LIBRARY_DOORS.map((d) => (
              <li key={d.href}>
                <Link href={d.href} className="text-ink-soft underline underline-offset-2">
                  {d.label}
                </Link>
              </li>
            ))}
          </ul>
          <p>Forest photographs from Unsplash, by {FOREST_CREDITS.join(", ")}.</p>
        </div>
      </div>
    </footer>
  );
}
