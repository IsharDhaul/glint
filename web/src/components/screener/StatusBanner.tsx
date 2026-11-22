import { ApiError } from "@/lib/api/client";

/**
 * API-down / no-build / error banner above the results (SPEC §3.3 states). Says what happened and
 * what is on screen: the last confirmed results, or a preview from this build's data that the
 * server hasn't confirmed.
 */
export function StatusBanner({
  error,
  keptStale = false,
  preview = false,
}: {
  error: unknown;
  /** Older results are still on screen, dimmed. */
  keptStale?: boolean;
  /** A live preview is on screen (computed in the browser, not yet confirmed by the server). */
  preview?: boolean;
}) {
  if (!error) return null;
  const kind = error instanceof ApiError ? error.kind : "http";
  if (kind === "no_build") {
    return (
      <div role="alert" className="space-y-1 rounded-panel border-l-2 border-caution bg-paper p-panel">
        <p className="text-prose text-ink">No build yet.</p>
        <p className="text-label text-ink-soft">
          Run <code className="font-code text-forest">glint refresh</code> first, then reload.
        </p>
      </div>
    );
  }
  const shown = preview
    ? "These results are a preview from this build's data, greyed out until the server confirms them. "
    : keptStale
      ? "Showing the last results, greyed out until it is back. "
      : "";
  return (
    <div role="alert" className="space-y-1 rounded-panel border-l-2 border-neg bg-paper p-panel">
      <p className="text-prose text-ink">{kind === "network" ? "API unreachable" : "The screen failed"}</p>
      <p className="text-label text-ink-soft">
        {kind === "network" ? shown : ""}
        {error instanceof Error ? error.message : String(error)}
      </p>
    </div>
  );
}
