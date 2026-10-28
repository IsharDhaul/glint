import { readFile } from "node:fs/promises";
import path from "node:path";
import { apiBaseUrl, isMockMode } from "./config";
import type { components } from "./types";

export type MetaResponse = components["schemas"]["MetaResponse"];

export type MetaResult =
  | { ok: true; meta: MetaResponse; source: "api" | "mock" }
  | { ok: false; reason: string };

/** Server-side only: reads /api/meta, or web/mocks/meta.json in mock mode. */
export async function loadMeta(): Promise<MetaResult> {
  if (isMockMode()) {
    try {
      const raw = await readFile(path.join(process.cwd(), "mocks", "meta.json"), "utf8");
      return { ok: true, meta: JSON.parse(raw) as MetaResponse, source: "mock" };
    } catch {
      return { ok: false, reason: "Mock mode is on but web/mocks/meta.json is missing. Run `make synthetic`." };
    }
  }
  const url = `${apiBaseUrl()}/api/meta`;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { message?: string } | null;
      return { ok: false, reason: `${url} returned ${res.status}: ${body?.message ?? res.statusText}` };
    }
    return { ok: true, meta: (await res.json()) as MetaResponse, source: "api" };
  } catch {
    return { ok: false, reason: `Can't reach the API at ${url}. Is \`make dev-api\` running?` };
  }
}
