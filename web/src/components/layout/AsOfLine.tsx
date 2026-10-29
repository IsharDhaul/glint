"use client";

import { ApiError } from "@/lib/api/client";
import { useMeta } from "@/lib/api/hooks";
import { formatDate, formatDateTimeEt } from "@/lib/format";

/** SPEC §2.11 freshness line, shown on every page. */
export function AsOfLine() {
  const meta = useMeta();
  if (meta.error) {
    const kind = meta.error instanceof ApiError ? meta.error.kind : "http";
    return (
      <p className="text-[11px] text-warn" role="status">
        {kind === "no_build" ? "No build yet: run glint refresh." : kind === "network" ? "API unreachable: data freshness unknown." : "Couldn't load build info."}
      </p>
    );
  }
  if (!meta.data) return <p className="text-[11px] text-muted">Loading build info…</p>;
  const m = meta.data;
  return (
    <p className="text-[11px] text-muted">
      Fundamentals: SEC bulk file of {formatDateTimeEt(m.as_of.fundamentals)} · Prices: close of {formatDate(m.as_of.prices)} · Build{" "}
      <span className="font-mono">{m.build_id ?? "—"}</span>, {formatDateTimeEt(m.built_at)}
    </p>
  );
}
