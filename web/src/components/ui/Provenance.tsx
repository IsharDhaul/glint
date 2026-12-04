import type { ReactNode } from "react";

// Where content comes from, on every panel that shows it (principles 1 and 13):
// - Real: from a filing, a price or a calculation on them. A brand dot and quiet text.
// - Illustrative: a model's words or an example. Ochre on the caution wash.
// - Fictional: about a fictional company (the calls area). The banner's hatched ochre, so it can
//   never be mistaken for the other two.

export type ProvenanceKind = "real" | "illustrative" | "fictional";

const LABEL: Record<ProvenanceKind, string> = { real: "Real", illustrative: "Illustrative", fictional: "Fictional" };

/** `detail` says what exactly ("Build data", "Agent draft, grounded", "Fictional sample call"). */
export function Provenance({ kind, detail, className = "" }: { kind: ProvenanceKind; detail?: ReactNode; className?: string }) {
  const text = (
    <span>
      <span className="font-semibold">{LABEL[kind]}</span>
      {detail && <>: {detail}</>}
    </span>
  );
  if (kind === "real")
    return (
      <span data-provenance="real" className={`inline-flex items-center gap-1.5 text-meta text-muted ${className}`}>
        <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-brand" />
        {text}
      </span>
    );
  if (kind === "illustrative")
    return (
      <span data-provenance="illustrative" className={`inline-flex items-center gap-1 rounded-control bg-caution-wash px-2 py-0.5 text-meta text-caution ${className}`}>
        {text}
      </span>
    );
  return (
    <span data-provenance="fictional" className={`banner-hatch inline-flex items-center gap-1 rounded-control px-2 py-0.5 text-meta text-on-banner ${className}`}>
      {text}
    </span>
  );
}
