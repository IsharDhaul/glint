// Server-render a panel with its API answers already in the query cache, for component tests
// (WT-69). The tests run in node: no DOM, no network, the markup as the first paint shows it.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

export function renderWith(element: ReactElement, cache: readonly (readonly [readonly unknown[], unknown])[]): string {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const [key, data] of cache) client.setQueryData(key, data);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, element));
}

const ENTITIES: Record<string, string> = { "&#x27;": "'", "&#39;": "'", "&quot;": '"', "&amp;": "&", "&lt;": "<", "&gt;": ">" };

/** The visible text of rendered markup, tags dropped and entities decoded (in one pass, so "&amp;lt;" stays "&lt;"), spaces collapsed. */
export function textOf(html: string): string {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;|&#39;|&quot;|&amp;|&lt;|&gt;/g, (e) => ENTITIES[e] ?? e)
    .replace(/\s+/g, " ")
    .replace(/ ([,.:;)])/g, "$1")
    .trim();
}
