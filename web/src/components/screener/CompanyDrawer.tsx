"use client";

import Link from "next/link";
import { Drawer } from "@/components/ui/Drawer";
import { useCompany } from "@/lib/api/hooks";
import { formatDate, formatFiscalYearEnd } from "@/lib/format";

/** Right drawer shell (SPEC §2.9). Step 9 fills in metrics, sparklines, flags, sources, why-passed. */
export function CompanyDrawer({ ticker, onClose }: { ticker: string | null; onClose: () => void }) {
  const company = useCompany(ticker);
  const c = company.data?.company;
  return (
    <Drawer
      open={ticker !== null}
      onClose={onClose}
      title={
        <>
          <span className="font-mono text-accent">{ticker}</span> {c?.name}
        </>
      }
      subtitle={
        c && [c.sic_description ?? c.sector, c.exchange, c.fiscal_year_end && `FY ends ${formatFiscalYearEnd(c.fiscal_year_end)}`, `Latest filing ${formatDate(c.last_quarterly_date ?? c.last_annual_date)}`]
          .filter(Boolean)
          .join(" · ")
      }
    >
      {company.isPending ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : company.error ? (
        <p role="alert" className="text-sm text-neg">
          {company.error.message}
        </p>
      ) : (
        <div className="space-y-3 text-sm">
          <p className="text-muted">Metrics, sparklines, flags and sources arrive in the next steps.</p>
          {ticker && (
            <Link href={`/company/${encodeURIComponent(ticker)}`} className="text-accent-2 underline underline-offset-2">
              Open the full company page
            </Link>
          )}
        </div>
      )}
    </Drawer>
  );
}
