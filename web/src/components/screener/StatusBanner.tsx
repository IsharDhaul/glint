import { ApiError } from "@/lib/api/client";

/** API-down / no-build / error banner above the results (SPEC §3.3 states). */
export function StatusBanner({ error, keptStale = false }: { error: unknown; /** Older results are still on screen, dimmed. */ keptStale?: boolean }) {
  if (!error) return null;
  const kind = error instanceof ApiError ? error.kind : "http";
  if (kind === "no_build") {
    return (
      <div role="alert" className="rounded border border-caution/60 bg-caution/10 p-panel text-label">
        <p className="font-medium">No build yet.</p>
        <p className="text-muted">
          Run <code className="rounded bg-dune px-1.5 py-0.5 font-code text-forest">glint refresh</code> first, then reload.
        </p>
      </div>
    );
  }
  return (
    <div role="alert" className="rounded border border-neg/60 bg-neg/10 p-panel text-label">
      <p className="font-medium text-neg">{kind === "network" ? "API unreachable" : "The screen failed"}</p>
      <p className="text-muted">
        {kind === "network" && keptStale ? "Showing the last results, greyed out until it is back. " : ""}
        {error instanceof Error ? error.message : String(error)}
      </p>
    </div>
  );
}
