import Link from "next/link";
import type { ReactNode } from "react";

export const metadata = { title: "About · Glint" };

// Placeholder content (WT-05). WT-10 owns the methodology text: it writes web/src/content/ and
// replaces the section bodies below. The section list follows SPEC §3.1 so the structure is fixed.
export default function Page() {
  return (
    <main className="mx-auto max-w-3xl space-y-6 px-4 py-8">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold">About Glint</h1>
        <p className="text-sm text-muted">
          A fundamentals-first screener for US-listed companies. Educational tool. <strong className="text-text">Not investment advice.</strong>
        </p>
        <p className="rounded border border-dashed border-line-strong p-panel text-xs text-muted">
          Draft: the full methodology arrives with WT-10. The principles below already hold throughout the app.
        </p>
      </header>

      <Section title="Methodology">
        <ul className="list-disc space-y-1 pl-5">
          <li>Every number that matters comes from the source filing. SEC XBRL filings are tier 1; market prices are a labelled tier 2.</li>
          <li>
            Glint computes every ratio itself and states its definition: formula, inputs, period basis and unit. See the{" "}
            <Link href="/metrics" className="text-accent-2 underline underline-offset-2">
              metric dictionary
            </Link>
            .
          </li>
          <li>A missing value is shown as “—” and a not-meaningful one as “n/m”, each with its reason. Nothing is estimated or filled.</li>
          <li>Flags are questions with evidence, not verdicts.</li>
        </ul>
      </Section>

      <Section title="Data sources and tiers">
        <p>Fundamentals: SEC EDGAR bulk XBRL files. Prices: daily end-of-day closes from a price provider, never intraday.</p>
      </Section>

      <Section title="Limits">
        <p>
          Glint shows what each screen excludes and why, and it won’t rank companies side by side when their numbers aren’t comparable
          (sector, currency, accounting standard).
        </p>
      </Section>

      <Section title="Survivorship and backtests">
        <p>
          There are no backtests. An honest one needs point-in-time fundamentals, delisted companies and their prices. Without those,
          every screen would look better than it was.
        </p>
      </Section>
    </main>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2 text-sm" aria-labelledby={title.replace(/\W+/g, "-").toLowerCase()}>
      <h2 id={title.replace(/\W+/g, "-").toLowerCase()} className="text-xs font-semibold tracking-widest text-muted uppercase">
        {title}
      </h2>
      {children}
    </section>
  );
}
