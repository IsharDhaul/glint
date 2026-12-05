"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { openPalette } from "./CommandPalette";
import { NAV_LIBRARY, NAV_MAIN, NAV_SETTINGS, type NavEntry } from "./nav";

const ITEM =
  "relative flex h-8 w-full items-center gap-2 rounded-control px-2.5 text-left text-label transition-colors duration-150 ease-out";
// The current entry: a dune step and the hand's mark at the rail's edge (Almanac: a row the page
// points at, in the one magenta).
const CURRENT = "bg-dune font-semibold text-ink before:absolute before:inset-y-1.5 before:-left-2 before:w-[3px] before:bg-hand";

function Entry({ entry, path }: { entry: NavEntry; path: string }) {
  if (entry.kind === "pending")
    return (
      <span aria-disabled="true" className={`${ITEM} text-muted`}>
        {entry.label}
        <span className="sr-only"> (not built yet)</span>
      </span>
    );
  const current = entry.match(path);
  // A registered page that isn't built yet reads quieter; its own page says what it will hold.
  const cls = `${ITEM} ${current ? CURRENT : `${entry.kind === "link" && entry.builtIn ? "text-muted" : "text-ink-soft"} hover:bg-dune hover:text-ink`}`;
  if (entry.kind === "search")
    return (
      <button type="button" onClick={openPalette} aria-current={current ? "page" : undefined} className={cls}>
        {entry.label}
        <kbd aria-hidden className="ml-auto rounded-control border border-line-strong px-1 text-meta font-normal text-muted">
          ⌘K
        </kbd>
      </button>
    );
  return (
    <Link href={entry.href} aria-current={current ? "page" : undefined} className={cls}>
      {entry.label}
      {entry.builtIn && <span className="sr-only"> (not built yet)</span>}
    </Link>
  );
}

/** The left rail (wide screens): main entries, the library, settings. Phones and tablets get the
 * same entries from the band's Menu. */
export function Rail() {
  const path = usePathname();
  return (
    <nav
      aria-label="Main"
      className="sticky top-[calc(var(--banner-h)+var(--header-h))] hidden h-[calc(100dvh-var(--banner-h)-var(--header-h))] w-rail shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-line bg-ground px-2 py-3 xl:flex"
    >
      <ul className="space-y-0.5">
        {NAV_MAIN.map((e) => (
          <li key={e.label}>
            <Entry entry={e} path={path} />
          </li>
        ))}
      </ul>
      <p id="rail-library" className="mx-2.5 mt-4 mb-1 text-meta font-medium text-muted">
        Library
      </p>
      <ul aria-labelledby="rail-library" className="space-y-0.5">
        {NAV_LIBRARY.map((e) => (
          <li key={e.label}>
            <Entry entry={e} path={path} />
          </li>
        ))}
      </ul>
      <div className="mt-auto border-t border-line pt-2">
        <Entry entry={NAV_SETTINGS} path={path} />
      </div>
    </nav>
  );
}
