import Link from "next/link";
import type { ReactNode } from "react";
import { FindCompany } from "@/components/home/FindCompany";
import { STUBS } from "@/components/layout/nav";
import { buttonClass } from "@/components/ui/Button";
import { Figure, type FigureName } from "@/components/ui/Figure";

export const metadata = { title: "Glint" };

type Feature = {
  id: string;
  name: string;
  /** One sentence, from the feature's own page or its registered stub (no claim it doesn't make). */
  what: string;
  /** The way in: a link to the screen, or (Research) the search that opens a company. */
  action: ReactNode;
  /** A small line figure for what the feature does (decoration: the words say it). */
  figure: FigureName;
};

const LINK = "text-label font-medium whitespace-nowrap text-ink underline decoration-line-strong underline-offset-4 hover:decoration-ink";
// Pages not built yet read one step quieter than the ones that work, so the working list leads.
const QUIET_LINK = "text-label whitespace-nowrap text-ink-soft underline decoration-line-strong underline-offset-4 hover:text-ink hover:decoration-ink";

const go = (href: string, label: string, className = LINK) => (
  <Link href={href} className={className}>
    {label}
  </Link>
);

/** Built and working today. */
const READY: Feature[] = [
  {
    id: "screener",
    name: "Screener",
    what: "Narrow every company in the universe with filters, and see at each step who was kept, who failed and who had no data.",
    action: go("/screener", "Open the screener"),
    figure: "sieve",
  },
  {
    id: "research",
    name: "Research",
    what: "One company's key metrics, flags and history, every figure with the filing it came from.",
    action: <FindCompany look="link" className={LINK} />,
    figure: "loupe",
  },
  {
    id: "presets",
    name: "Presets",
    what: "Starting points from published screens and common heuristics, each with what it misses.",
    action: go("/presets", "Browse presets"),
    figure: "drawer",
  },
  {
    id: "metrics",
    name: "Metrics",
    what: "Every metric Glint computes, with its formula, inputs, basis and unit.",
    action: go("/metrics", "Read the dictionary"),
    figure: "format",
  },
  {
    id: "about",
    name: "About",
    what: "How Glint gets its numbers, what it leaves out, and where its numbers can mislead.",
    action: go("/about", "How Glint works"),
    figure: "query",
  },
];

/** Registered routes whose pages aren't built yet: their words are the stubs' own (nav.ts). */
const PLANNED: Feature[] = (["/calls", "/pitches", "/fund", "/room", "/saved"] as const).map((route) => {
  const stub = STUBS[route]!;
  return { id: route.slice(1), name: stub.title, what: stub.what, action: go(route, `${stub.title} page`, QUIET_LINK), figure: stub.figure };
});

function Index({ id, title, note, features, quiet = false }: { id: string; title: string; note?: string; features: Feature[]; quiet?: boolean }) {
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id={id} className="text-section font-semibold text-ink">
          {title}
        </h2>
        {note && <p className="text-label text-muted">{note}</p>}
      </div>
      <ul className="border-t-2 border-rule bg-paper">
        {features.map((f) => (
          <li key={f.id} className="border-b border-line last:border-b-0">
            <section
              aria-labelledby={`feature-${f.id}`}
              className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-5 gap-y-1.5 px-panel py-4 md:grid-cols-[5.5rem_10rem_minmax(0,1fr)_auto] md:items-center md:gap-x-8"
            >
              <Figure name={f.figure} className="row-span-3 w-18 md:row-span-1 md:w-22" />
              <h3 id={`feature-${f.id}`} className={`text-prose ${quiet ? "font-medium text-ink-soft" : "font-semibold text-ink"}`}>
                {f.name}
              </h3>
              <p className={`max-w-measure text-prose ${quiet ? "text-muted" : "text-ink-soft"}`}>{f.what}</p>
              <div className="pt-1 md:justify-self-end md:pt-0">{f.action}</div>
            </section>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Home: what Glint is, then one entry per feature with the way into it. */
export default function Home() {
  return (
    <main className="mx-auto w-full max-w-page space-y-section px-4 py-6 lg:px-gutter lg:py-8">
      <header className="max-w-measure space-y-4">
        <h1 className="text-display font-semibold text-ink">Fundamentals you can trace to the filing</h1>
        <p className="text-prose text-ink-soft">
          Glint screens US companies on figures it computes itself from SEC filings, and shows where each one came from.
        </p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Link href="/screener" className={buttonClass("primary")}>
            Open the screener
          </Link>
          <FindCompany />
        </div>
      </header>

      <Index id="ready" title="Ready to use" features={READY} />
      <Index id="planned" title="Not built yet" note="Each page says what it will hold." features={PLANNED} quiet />
    </main>
  );
}
