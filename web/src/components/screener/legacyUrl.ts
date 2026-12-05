import { SCREENER_PATH } from "@/lib/screen/url";

/**
 * v0.1 put the screener on `/`, so shared links look like `/?s=…&t=…&d=1&c=…` (and the palette
 * opened `/?preset=…`). D20 moves the screener to `/screener`; this says where such a link goes.
 *
 * - Any screener parameter (`s`, `t`, `d`, `c`, `preset`) marks a screener link. It goes to
 *   `/screener` with the query string exactly as it was, other parameters (`mock=`) included.
 * - A bare `/` also goes to the screener until WT-34 puts the dashboard there. Then WT-34 passes
 *   `bareToScreener = false`: a bare `/` renders the dashboard and old links keep redirecting.
 */
export const LEGACY_SCREENER_PARAMS = ["s", "t", "d", "c", "preset"] as const;

export type PageSearchParams = Record<string, string | string[] | undefined>;

/** The query string for `searchParams` as Next.js hands them to a page, in their original order. */
export function toQueryString(searchParams: PageSearchParams): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(searchParams)) {
    if (v === undefined) continue;
    for (const one of Array.isArray(v) ? v : [v]) params.append(k, one);
  }
  const q = params.toString();
  return q ? `?${q}` : "";
}

export function isLegacyScreenerLink(searchParams: PageSearchParams): boolean {
  return LEGACY_SCREENER_PARAMS.some((k) => searchParams[k] !== undefined);
}

/** Where `/` with these parameters goes, or null to render `/` itself. */
export function legacyRedirect(searchParams: PageSearchParams, bareToScreener = true): string | null {
  if (!isLegacyScreenerLink(searchParams) && !bareToScreener) return null;
  return `${SCREENER_PATH}${toQueryString(searchParams)}`;
}
