"use client";

import { memo, useMemo } from "react";

import Link from "next/link";
import { CompanyView } from "@/components/company/CompanyView";
import { Drawer } from "@/components/ui/Drawer";
import { useCompany, useMetrics } from "@/lib/api/hooks";
import { encodeScreen } from "@/lib/screen/codec";
import type { Screen } from "@/lib/screen/types";

/** Right drawer quick view (SPEC §2.9), with why-it-passed for the screen it was opened from. */
export const CompanyDrawer = memo(function CompanyDrawer({ ticker, screen, onClose }: { ticker: string | null; screen: Screen | null; onClose: () => void }) {
  const company = useCompany(ticker, screen);
  const metrics = useMetrics();
  const c = company.data?.company;
  const same = c && ticker && c.tickers.some((t) => t.toUpperCase() === ticker.toUpperCase());
  const pageHref = useMemo(
    () => (ticker ? `/company/${encodeURIComponent(ticker)}${screen?.filters?.children?.length ? `?s=${encodeScreen(screen)}` : ""}` : "#"),
    [ticker, screen],
  );

  return (
    <Drawer
      open={ticker !== null}
      onClose={onClose}
      title={
        <>
          <span className="num font-semibold text-forest">{ticker}</span> {same ? c?.name : null}
        </>
      }
      subtitle={same && c ? [c.sic_description ?? c.sector, c.exchange].filter(Boolean).join(" · ") : null}
    >
      {company.error ? (
        <p role="alert" className="text-label text-neg">
          {company.error.message}
        </p>
      ) : !company.data || !same || !metrics.data ? (
        <div className="space-y-2" role="status" aria-label="Loading company">
          {Array.from({ length: 6 }, (_, k) => (
            <div key={k} className="h-6 animate-pulse rounded-panel bg-dune" />
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          <Link href={pageHref} className="inline-block text-label text-forest underline underline-offset-2">
            Open the full company page
          </Link>
          <CompanyView data={company.data} metrics={metrics.data.metrics} screen={screen} variant="drawer" />
        </div>
      )}
    </Drawer>
  );
});
