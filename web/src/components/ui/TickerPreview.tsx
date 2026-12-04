"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useCompany } from "@/lib/api/hooks";
import { formatDate, formatPrice, formatUsdShort } from "@/lib/format";
import { displayName } from "@/lib/names";
import { MISSING_GLYPH, NOTE_DISPLAY, NOT_MEANINGFUL_GLYPH, type CellNote } from "@/lib/notes";
import { Popover } from "./Popover";
import { Skeleton } from "./Skeleton";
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

/**
 * A missing value inside the preview: the glyph and its reason in words, inline (principle 3).
 * A tooltip can't hold another focusable tooltip, so NullValue's hover tip isn't used here.
 */
function Missing({ note, reason }: { note?: CellNote | null; reason: string }) {
  const display = note ? NOTE_DISPLAY[note.code] : null;
  return (
    <span className="font-normal text-muted">
      {display?.shown === "n/m" ? NOT_MEANINGFUL_GLYPH : MISSING_GLYPH} ({display?.label ?? reason})
    </span>
  );
}

/** A build date, or the missing mark with its reason. */
function AsOf({ iso, reason }: { iso: string | null | undefined; reason: string }) {
  return iso ? <DateText iso={iso}>{formatDate(iso)}</DateText> : <Missing reason={reason} />;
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
  // A tooltip can't hold controls or an alert: say what failed and where to go instead.
  if (q.isError || !q.data) return <p className="w-60 text-ink-soft">Company data didn&apos;t load. Open the company page to try again.</p>;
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
          {typeof price?.value === "number" ? formatPrice(price.value) : <Missing note={price?.note} reason="no price in this build" />}
        </dd>
        <dt>Market cap</dt>
        <dd className="num text-right font-semibold text-ink">
          {typeof cap?.value === "number" ? formatUsdShort(cap.value) : <Missing note={cap?.note} reason="no market cap in this build" />}
        </dd>
      </dl>
      <p className="border-t border-line pt-1.5 text-muted">
        Close of <AsOf iso={as_of.prices} reason="no price date in this build" />; shares from filings as of{" "}
        <AsOf iso={as_of.fundamentals} reason="no filings date in this build" />.
      </p>
    </div>
  );
}
