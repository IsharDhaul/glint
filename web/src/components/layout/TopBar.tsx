"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Menu } from "@/components/ui/Menu";
import { Wordmark } from "@/components/ui/Wordmark";
import { SettingsMenu } from "@/components/PrefsToggles";
import { FOREST_CREDITS } from "@/lib/forest";
import { CommandPalette, openPalette } from "./CommandPalette";
import { AsOfLine } from "./AsOfLine";
import { LIBRARY_DOORS, NAV_ALL, NAV_MAIN, type NavEntry } from "./nav";
import { ShortcutsHelp } from "./ShortcutsHelp";

const ITEM = "relative inline-flex h-10 items-center px-3 text-prose transition-colors duration-150 ease-out";
// The current page: ink text and a short gold rule under it (brand stays a small mark).
const CURRENT = "text-ink after:absolute after:inset-x-3 after:bottom-1 after:h-0.5 after:rounded-full after:bg-brand";
const REST = "text-ink-soft hover:text-ink";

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
 * The top bar on every page (HANDOFF.md §3, as on the design canvas): the wordmark, the modules,
 * ⌘K search, settings and the way into the fund, with no band of its own. At the top of a page it
 * is see-through and sits over the page's photo; once the page scrolls it takes the ground colour
 * so text never runs under it. Below xl the modules fold into the Menu. The as-of line (SPEC
 * §2.11) is in the page under the bar, part of the same banner, and scrolls away with the page.
 */
export function TopBar() {
  const path = usePathname();
  const router = useRouter();
  const [solid, setSolid] = useState(false);
  useEffect(() => {
    const onScroll = () => setSolid(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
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
    <header className="contents">
      <div
        data-topbar
        data-solid={solid}
        className={`sticky top-banner z-30 flex h-(--header-h) items-center gap-x-3 px-4 transition-colors duration-200 ease-out sm:gap-x-5 sm:px-10 ${solid ? "bg-ground/90 shadow-card backdrop-blur-md" : ""}`}
      >
        <Link href="/" aria-label="Glint, home" className="mr-1 inline-flex items-center pb-1">
          <Wordmark />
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
        <div className="ml-auto flex items-center gap-1.5 sm:gap-3">
          <CommandPalette />
          <SettingsMenu />
          {/* Below xl the modules are hidden, so the Menu is the page's navigation landmark. */}
          <nav aria-label="Site menu" className="xl:hidden">
            <Menu label="Menu" variant="band" align="end" items={items} />
          </nav>
          <ShortcutsHelp />
          <Link
            href="/fund"
            className="hidden h-10 items-center rounded-control bg-brand px-4 text-prose font-semibold text-on-brand transition-colors duration-150 ease-out hover:bg-brand/90 md:inline-flex"
          >
            Open your fund
          </Link>
        </div>
      </div>
      <div className="relative z-20 flex min-h-(--asof-h) items-center px-4 sm:px-10">
        {/* Shaded, because on most pages this line sits on the header photo (HANDOFF §4: no text on
            an unshaded photo). ground at 80% keeps ink-soft above 4.5:1 even over a white patch. */}
        <div className="w-fit rounded-control bg-ground/80 px-2 py-0.5 backdrop-blur-sm">
          <AsOfLine />
        </div>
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
