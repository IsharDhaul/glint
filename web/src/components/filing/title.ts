// The company's name in the annual report's title.

/** A ticker without its case or punctuation: "brk.b" and "BRK-B" are the same share class. */
const tickerKey = (t: string) => t.toUpperCase().replace(/[^A-Z0-9]/g, "");

/** The build's name for `ticker` among search hits (its cleaned name, as search and every page show it), or null. */
export function builtName(hits: readonly { ticker: string; name: string }[] | undefined, ticker: string): string | null {
  return hits?.find((h) => tickerKey(h.ticker) === tickerKey(ticker))?.name ?? null;
}

/**
 * Which name the title carries, in order: the build's name for the company ("Adobe"), so the page
 * names it as the research report and the pitch do; else the filing's own ("ADOBE INC.", as EDGAR
 * holds it), for a filing whose company the build does not have; else the ticker. While the build
 * is still being asked, the ticker: the filing's name is not shown first and then swapped.
 */
export function titleName({ built, asking, filed, ticker }: { built: string | null; asking: boolean; filed: string | null; ticker: string }): string {
  if (built) return built;
  if (asking) return ticker;
  return filed ?? ticker;
}
