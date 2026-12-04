"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useCompany } from "@/lib/api/hooks";
import { formatDate, formatPrice, formatUsdShort } from "@/lib/format";
import { displayName } from "@/lib/names";
import { NullValue } from "./NullValue";
import { Popover } from "./Popover";
import { Skeleton } from "./Skeleton";
import { ErrorState } from "./States";
import { DateText } from "./Type";

/**
 * A ticker that links to its company page and, on hover or focus, previews the company: display
 * name, sector, price and market cap, each with its source. One popover at a time; the company is
 * fetched only once the preview opens. Every figure is from the build (no estimates).
 */
export function TickerPreview({ ticker, children, className = "" }: { ticker: string; children?: ReactNode; className?: string }) {
  return (
    <Popover
      placement="bottom-start"
      trigger={(props) => (
        <Link
          {...(props as object)}
          href={`/company/${encodeURIComponent(ticker)}`}
          className={`num rounded-control font-semibold text-brand underline decoration-dotted decoration-1 underline-offset-2 ${className}`}
        >
          {children ?? ticker}
        </Link>
      )}
    >
      {() => <PreviewBody ticker={ticker} />}
    </Popover>
  );
}

function PreviewBody({ ticker }: { ticker: string }) {
  const q = useCompany(ticker);
  if (q.isPending)
    return (
      <div role="status" className="w-60 space-y-2" aria-busy="true" aria-label={`Loading ${ticker}`}>
        <Skeleton shape="line" width="60%" />
        <Skeleton shape="line" width="40%" />
        <Skeleton shape="line" />
      </div>
    );
  if (q.isError || !q.data) return <ErrorState source="Company data" compact onRetry={() => void q.refetch()} />;
  const { company, metrics, as_of } = q.data;
  const price = metrics.price;
  const cap = metrics.market_cap;
  return (
    <div className="w-60 space-y-2">
      <p>
        <span className="num font-semibold text-brand">{ticker}</span> <span className="text-label text-ink">{displayName(company.name)}</span>
      </p>
      <p className="text-muted">{company.sector}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        <dt>Price</dt>
        <dd className="num text-right font-semibold text-ink">
          {typeof price?.value === "number" ? formatPrice(price.value) : <NullValue note={price?.note} fallbackReason="No price in this build." />}
        </dd>
        <dt>Market cap</dt>
        <dd className="num text-right font-semibold text-ink">
          {typeof cap?.value === "number" ? formatUsdShort(cap.value) : <NullValue note={cap?.note} fallbackReason="No market cap in this build." />}
        </dd>
      </dl>
      <p className="border-t border-line pt-1.5 text-muted">
        Close of <DateText iso={as_of.prices}>{formatDate(as_of.prices)}</DateText>; shares from filings as of{" "}
        <DateText iso={as_of.fundamentals}>{formatDate(as_of.fundamentals)}</DateText>.
      </p>
    </div>
  );
}
