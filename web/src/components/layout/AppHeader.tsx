"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { SettingsMenu } from "@/components/PrefsToggles";
import { CommandPalette } from "./CommandPalette";
import { AsOfLine } from "./AsOfLine";
import { ShortcutsHelp } from "./ShortcutsHelp";

const NAV = [
  { href: "/", label: "Screener" },
  { href: "/presets", label: "Presets" },
  { href: "/metrics", label: "Metrics" },
  { href: "/about", label: "About" },
];

/** The forest band: wordmark, navigation (inactive items soft), and settings. */
export function AppHeader() {
  const path = usePathname();
  return (
    <header className="sticky top-banner z-20">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1 bg-forest px-4 py-2">
        <Link href="/" className="text-section font-semibold text-on-forest">
          Glint
        </Link>
        <nav aria-label="Main" className="flex items-center gap-1">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-control border-b-2 px-2 py-1 text-label transition-colors duration-150 ease-out ${
                  active ? "border-on-forest text-on-forest" : "border-transparent text-sand-soft hover:text-on-forest"
                }`}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <CommandPalette />
          <SettingsMenu />
          <ShortcutsHelp />
        </div>
      </div>
      <div className="border-b border-line bg-sand px-4 py-1">
        <AsOfLine />
      </div>
    </header>
  );
}

export function AppFooter() {
  return (
    <footer className="border-t border-line px-4 py-4 text-meta text-muted">
      Educational tool. Not investment advice. Fundamentals come from SEC XBRL filings; prices are a labelled second tier.{" "}
      <Link href="/about" className="text-ink-soft underline underline-offset-2">
        How Glint works
      </Link>
    </footer>
  );
}
