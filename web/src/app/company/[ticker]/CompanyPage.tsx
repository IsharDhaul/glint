"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CompanyView } from "@/components/company/CompanyView";
import { StatusBanner } from "@/components/screener/StatusBanner";
import { useCompany, useMetrics } from "@/lib/api/hooks";
import { decodeScreen } from "@/lib/screen/codec";

/** Full-page company view (SPEC §3.1). `?s=` carries the screen for why-it-passed. */
export function CompanyPage({ ticker }: { ticker: string }) {
  const params = useSearchParams();
  const screen = decodeScreen(params.get("s"));
  const company = useCompany(ticker, screen);
  const metrics = useMetrics();
  const err = company.error ?? metrics.error;

  return (
    <main className="mx-auto max-w-6xl space-y-4 px-4 py-6">
      <Link href={screen ? `/?s=${params.get("s")}` : "/"} className="text-label text-forest underline underline-offset-2">
        ← Back to {screen ? screen.name : "the screener"}
      </Link>
      {err ? (
        <StatusBanner error={err} />
      ) : !company.data || !metrics.data ? (
        <div className="space-y-2" role="status" aria-label="Loading company">
          {Array.from({ length: 8 }, (_, k) => (
            <div key={k} className="h-6 animate-pulse rounded-panel bg-dune" />
          ))}
        </div>
      ) : (
        <CompanyView data={company.data} metrics={metrics.data.metrics} screen={screen} variant="page" />
      )}
    </main>
  );
}
