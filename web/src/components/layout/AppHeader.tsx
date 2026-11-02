"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { DensityToggle, ThemeToggle } from "@/components/PrefsToggles";
import { AsOfLine } from "./AsOfLine";
import { ShortcutsHelp } from "./ShortcutsHelp";

const NAV = [
  { href: "/", label: "Screener" },
  { href: "/presets", label: "Presets" },
  { href: "/metrics", label: "Metrics" },
  { href: "/about", label: "About" },
];

export function AppHeader() {
  const path = usePathname();
  return (
    <header className="sticky top-banner z-20 border-b border-line bg-surface/95 backdrop-blur">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-1.5">
        <Link href="/" className="flex items-center gap-1.5 text-sm font-bold tracking-[0.2em] text-accent">
          <span aria-hidden>◆</span> GLINT
        </Link>
        <nav aria-label="Main" className="flex items-center gap-1">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={`rounded px-2 py-1 text-sm transition-colors duration-150 ease-out ${active ? "bg-surface-2 text-text" : "text-muted hover:text-text"}`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-1">
          <ShortcutsHelp />
          <ThemeToggle />
          <DensityToggle />
        </div>
      </div>
      <div className="border-t border-line px-4 py-1">
        <AsOfLine />
      </div>
    </header>
  );
}

export function AppFooter() {
  return (
    <footer className="border-t border-line px-4 py-3 text-center text-xs text-muted">
      Educational tool. Not investment advice. Fundamentals from SEC XBRL filings; prices are a labelled second tier. <Link href="/about" className="underline underline-offset-2 hover:text-text">Methodology</Link>
    </footer>
  );
}
