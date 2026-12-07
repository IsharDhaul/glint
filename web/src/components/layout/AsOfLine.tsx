"use client";

import { ApiError } from "@/lib/api/client";
import { useMeta } from "@/lib/api/hooks";
import { DateText, Id } from "@/components/ui/Type";
import { formatDate, formatDateTimeEt } from "@/lib/format";

/** SPEC §2.11 freshness line, shown on every page. */
export function AsOfLine() {
  const meta = useMeta();
  if (meta.error) {
    const kind = meta.error instanceof ApiError ? meta.error.kind : "http";
    return (
      <p className="text-meta text-caution" role="status">
        {kind === "no_build" ? "No build yet: run glint refresh." : kind === "network" ? "Can't reach the API, so data freshness is unknown." : "Build info didn't load. Reload to try again."}
      </p>
    );
  }
  if (!meta.data) return <p className="text-meta text-ink-soft">Loading build info…</p>;
  const m = meta.data;
  return (
    <p className="text-meta text-ink-soft">
      Filings as of <DateText iso={m.as_of.fundamentals}>{formatDateTimeEt(m.as_of.fundamentals)}</DateText>. Prices at the close of{" "}
      <DateText iso={m.as_of.prices}>{formatDate(m.as_of.prices)}</DateText>. Build <Id>{m.build_id ?? "—"}</Id>, built{" "}
      <DateText iso={m.built_at}>{formatDateTimeEt(m.built_at)}</DateText>.
    </p>
  );
}
